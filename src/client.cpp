#include <arpa/inet.h>
#include <csignal>
#include <cstring>
#include <ctime>
#include <fcntl.h>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <openssl/bio.h>
#include <openssl/crypto.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/hmac.h>
#include <openssl/pem.h>
#include <openssl/rand.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#include <poll.h>
#include <sstream>
#include <string>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <unistd.h>
#include <vector>

static double now_ms() {
    timespec ts{};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<double>(ts.tv_sec) * 1000.0 + static_cast<double>(ts.tv_nsec) / 1e6;
}

static std::string json_escape(const std::string& s) {
    std::string out;
    for (char c : s) {
        if (c == '"' || c == '\\') out += '\\';
        if (c == '\n' || c == '\r') out += ' ';
        else out += c;
    }
    return out;
}

static std::string to_hex(const unsigned char* data, size_t len) {
    std::ostringstream oss;
    oss << std::hex << std::setfill('0');
    for (size_t i = 0; i < len; ++i) {
        oss << std::setw(2) << static_cast<int>(data[i]);
    }
    return oss.str();
}

static bool load_or_create_cache_key(const std::string& key_path, std::vector<unsigned char>& key_out) {
    key_out.assign(32, 0);
    std::ifstream in(key_path, std::ios::binary);
    if (in) {
        in.read(reinterpret_cast<char*>(key_out.data()), 32);
        if (in.gcount() == 32) return true;
    }
    if (RAND_bytes(key_out.data(), 32) != 1) return false;
    int fd = open(key_path.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) return false;
    ssize_t w = write(fd, key_out.data(), 32);
    close(fd);
    chmod(key_path.c_str(), 0600);
    return (w == 32);
}

static std::string compute_ticket_hmac(
    const std::vector<unsigned char>& key,
    const std::string& peer_id,
    const std::string& ca_path,
    const std::string& groups,
    const std::string& auth_epoch,
    const std::string& pem_body
) {
    std::string msg = peer_id + "|" + ca_path + "|" + groups + "|" + auth_epoch + "|" + pem_body;
    unsigned char mac[EVP_MAX_MD_SIZE];
    unsigned int mac_len = 0;
    if (!HMAC(EVP_sha256(), key.data(), static_cast<int>(key.size()),
              reinterpret_cast<const unsigned char*>(msg.data()), msg.size(),
              mac, &mac_len)) {
        return "";
    }
    return to_hex(mac, mac_len);
}

static bool write_file_0600(const std::string& path, const std::string& content) {
    int fd = open(path.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) return false;
    size_t total = 0;
    while (total < content.size()) {
        ssize_t n = write(fd, content.data() + total, content.size() - total);
        if (n <= 0) {
            close(fd);
            return false;
        }
        total += static_cast<size_t>(n);
    }
    int rc = close(fd);
    chmod(path.c_str(), 0600);
    return (rc == 0);
}

struct TicketCapture {
    std::string out_path;
    std::string peer_id;
    std::string ca_path;
    std::string groups;
    std::string auth_epoch;
    std::vector<unsigned char> cache_key;
    bool received = false;
    bool saved = false;
    std::string save_error;
    long lifetime_sec = 0;
};
static TicketCapture g_ticket;

static int on_new_session(SSL* /*ssl*/, SSL_SESSION* sess) {
    g_ticket.received = true;
    g_ticket.lifetime_sec = static_cast<long>(SSL_SESSION_get_ticket_lifetime_hint(sess));
    if (!g_ticket.out_path.empty()) {
        BIO* mem = BIO_new(BIO_s_mem());
        if (!mem) {
            g_ticket.save_error = "BIO_new(BIO_s_mem) failed";
            return 0;
        }
        if (PEM_write_bio_SSL_SESSION(mem, sess) != 1) {
            BIO_free(mem);
            g_ticket.save_error = "PEM_write_bio_SSL_SESSION failed";
            return 0;
        }
        char* pem_ptr = nullptr;
        long pem_len = BIO_get_mem_data(mem, &pem_ptr);
        std::string pem_body(pem_ptr, static_cast<size_t>(pem_len));
        BIO_free(mem);

        std::string mac_hex = compute_ticket_hmac(
            g_ticket.cache_key, g_ticket.peer_id, g_ticket.ca_path,
            g_ticket.groups, g_ticket.auth_epoch, pem_body
        );
        if (mac_hex.empty()) {
            g_ticket.save_error = "HMAC-SHA256 computation failed";
            return 0;
        }

        std::ostringstream meta_ss;
        meta_ss << "peer_id=" << g_ticket.peer_id << "\n"
                << "ca_path=" << g_ticket.ca_path << "\n"
                << "groups=" << g_ticket.groups << "\n"
                << "auth_epoch=" << g_ticket.auth_epoch << "\n"
                << "hmac=" << mac_hex << "\n";

        if (!write_file_0600(g_ticket.out_path, pem_body)) {
            g_ticket.save_error = "failed writing ticket PEM file";
            return 0;
        }
        if (!write_file_0600(g_ticket.out_path + ".meta", meta_ss.str())) {
            g_ticket.save_error = "failed writing ticket metadata file";
            return 0;
        }
        g_ticket.saved = true;
    }
    return 0;
}

// Non-blocking connect with poll() + SO_ERROR so EINPROGRESS is handled cleanly (V2-04)
static bool connect_with_timeout(int fd, const sockaddr* addr, socklen_t addrlen, int timeout_ms, std::string& err_out) {
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) {
        err_out = std::string("fcntl O_NONBLOCK failed: ") + std::strerror(errno);
        return false;
    }

    int rc = connect(fd, addr, addrlen);
    if (rc < 0 && errno != EINPROGRESS) {
        err_out = std::string("TCP connect failed: ") + std::strerror(errno);
        return false;
    }

    if (rc < 0 && errno == EINPROGRESS) {
        double deadline = now_ms() + static_cast<double>(timeout_ms);
        while (true) {
            double rem = deadline - now_ms();
            if (rem <= 0.0) {
                err_out = "TCP connect timed out";
                return false;
            }
            pollfd pfd{};
            pfd.fd = fd;
            pfd.events = POLLOUT;
            int prc = poll(&pfd, 1, static_cast<int>(rem));
            if (prc < 0) {
                if (errno == EINTR) continue;
                err_out = std::string("poll failed during connect: ") + std::strerror(errno);
                return false;
            }
            if (prc == 0) {
                err_out = "TCP connect timed out";
                return false;
            }
            int so_err = 0;
            socklen_t so_len = sizeof(so_err);
            if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &so_err, &so_len) < 0) {
                err_out = std::string("getsockopt SO_ERROR failed: ") + std::strerror(errno);
                return false;
            }
            if (so_err != 0) {
                err_out = std::string("TCP connect failed: ") + std::strerror(so_err);
                return false;
            }
            break;
        }
    }

    // Restore blocking mode for OpenSSL I/O with explicit socket timeouts
    fcntl(fd, F_SETFL, flags);
    timeval tv{};
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    return true;
}

int main(int argc, char* argv[]) {
    std::string host = "localhost";
    int port = 4433;
    std::string ca_path = "certs/ca.crt";
    std::string verify_host = "";
    std::string groups = "X25519MLKEM768";
    std::string psk_mode = "psk_ke";
    std::string ticket_in = "";
    std::string ticket_out = "";
    std::string cache_key_path = "/tmp/.pqtls_cache_key";
    std::string auth_epoch = "1";
    size_t payload_bytes = 256;
    int timeout_ms = 5000;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--host" && i + 1 < argc) host = argv[++i];
        else if (arg == "--port" && i + 1 < argc) port = std::stoi(argv[++i]);
        else if (arg == "--ca" && i + 1 < argc) ca_path = argv[++i];
        else if (arg == "--verify-host" && i + 1 < argc) verify_host = argv[++i];
        else if (arg == "--groups" && i + 1 < argc) groups = argv[++i];
        else if (arg == "--psk-mode" && i + 1 < argc) psk_mode = argv[++i];
        else if (arg == "--ticket-in" && i + 1 < argc) ticket_in = argv[++i];
        else if (arg == "--ticket-out" && i + 1 < argc) ticket_out = argv[++i];
        else if (arg == "--cache-key" && i + 1 < argc) cache_key_path = argv[++i];
        else if (arg == "--auth-epoch" && i + 1 < argc) auth_epoch = argv[++i];
        else if (arg == "--payload-bytes" && i + 1 < argc) payload_bytes = std::stoul(argv[++i]);
        else if (arg == "--timeout-ms" && i + 1 < argc) timeout_ms = std::stoi(argv[++i]);
    }
    if (verify_host.empty()) verify_host = host;

    if (!load_or_create_cache_key(cache_key_path, g_ticket.cache_key)) {
        std::cout << "{\"ok\":false,\"error\":\"failed to initialize ticket cache HMAC key\"}\n";
        return 1;
    }
    g_ticket.out_path = ticket_out;
    g_ticket.peer_id = verify_host;
    g_ticket.ca_path = ca_path;
    g_ticket.groups = groups;
    g_ticket.auth_epoch = auth_epoch;

    std::signal(SIGPIPE, SIG_IGN);

    bool ok = false;
    bool ticket_presented = false;
    bool ticket_identity_mismatch = false;
    bool ticket_tampered = false;
    bool session_reused = false;
    bool ack_received = false;
    std::string negotiated_group = "none";
    std::string cipher_name = "none";
    std::string error_msg = "";

    double t_start = 0.0;
    double tcp_connect_ms = 0.0;
    double tls_handshake_ms = 0.0;
    double app_exchange_ms = 0.0;
    double ttfa_ms = 0.0;

    uint64_t tls_bytes_tx = 0;
    uint64_t tls_bytes_rx = 0;
    uint32_t tcp_retrans = 0;
    uint32_t tcp_rtt_us = 0;

    SSL_CTX* ctx = SSL_CTX_new(TLS_client_method());
    if (!ctx) {
        std::cout << "{\"ok\":false,\"error\":\"SSL_CTX_new failed\"}\n";
        return 1;
    }

    SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION);
    SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION);
    SSL_CTX_set_max_early_data(ctx, 0);

    if (SSL_CTX_set1_groups_list(ctx, groups.c_str()) != 1) {
        SSL_CTX_free(ctx);
        std::cout << "{\"ok\":false,\"error\":\"invalid groups list\"}\n";
        return 1;
    }

    if (SSL_CTX_load_verify_locations(ctx, ca_path.c_str(), nullptr) != 1) {
        SSL_CTX_free(ctx);
        std::cout << "{\"ok\":false,\"error\":\"failed to load CA cert\"}\n";
        return 1;
    }
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, nullptr);
    SSL_CTX_set_session_cache_mode(ctx, SSL_SESS_CACHE_CLIENT | SSL_SESS_CACHE_NO_INTERNAL_STORE);
    SSL_CTX_sess_set_new_cb(ctx, on_new_session);
    if (psk_mode == "psk_ke") {
        SSL_CTX_set_options(ctx, SSL_OP_ALLOW_NO_DHE_KEX);
    }

    // Verify HMAC-SHA256 integrity AND identity/CA/auth_epoch binding before loading saved ticket (V2-01)
    SSL_SESSION* saved_session = nullptr;
    if (!ticket_in.empty()) {
        std::ifstream pem_in(ticket_in, std::ios::binary);
        std::ifstream meta_in(ticket_in + ".meta");
        if (pem_in && meta_in) {
            std::ostringstream pem_ss;
            pem_ss << pem_in.rdbuf();
            std::string pem_body = pem_ss.str();

            std::string s_peer, s_ca, s_grp, s_auth, s_hmac;
            std::string line;
            while (std::getline(meta_in, line)) {
                if (line.rfind("peer_id=", 0) == 0) s_peer = line.substr(8);
                else if (line.rfind("ca_path=", 0) == 0) s_ca = line.substr(8);
                else if (line.rfind("groups=", 0) == 0) s_grp = line.substr(7);
                else if (line.rfind("auth_epoch=", 0) == 0) s_auth = line.substr(11);
                else if (line.rfind("hmac=", 0) == 0) s_hmac = line.substr(5);
            }

            std::string expected_hmac = compute_ticket_hmac(
                g_ticket.cache_key, s_peer, s_ca, s_grp, s_auth, pem_body
            );
            bool hmac_ok = (!s_hmac.empty() && s_hmac.size() == expected_hmac.size() &&
                            CRYPTO_memcmp(s_hmac.data(), expected_hmac.data(), s_hmac.size()) == 0);
            if (!hmac_ok) {
                ticket_tampered = true;
            } else if (s_peer != verify_host || s_ca != ca_path || s_auth != auth_epoch) {
                ticket_identity_mismatch = true;
            } else {
                BIO* mem = BIO_new_mem_buf(pem_body.data(), static_cast<int>(pem_body.size()));
                if (mem) {
                    saved_session = PEM_read_bio_SSL_SESSION(mem, nullptr, nullptr, nullptr);
                    BIO_free(mem);
                }
            }
        } else if (pem_in) {
            // PEM exists without valid authenticated metadata
            ticket_tampered = true;
        }
    }

    addrinfo hints{}, *res = nullptr;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    std::string port_str = std::to_string(port);

    std::string payload = "PQTLS_MED_TELEM:";
    if (payload_bytes < 2) payload_bytes = 2;
    if (payload.size() >= payload_bytes) {
        payload = payload.substr(0, payload_bytes - 1);
    } else {
        payload.append(payload_bytes - 1 - payload.size(), 'A');
    }
    payload.push_back('\n');

    int fd = -1;
    if (getaddrinfo(host.c_str(), port_str.c_str(), &hints, &res) != 0 || !res) {
        error_msg = "DNS/host lookup failed";
    } else {
        fd = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
        if (fd >= 0) {
            int nodelay = 1;
            setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &nodelay, sizeof(nodelay));
            t_start = now_ms();
            if (!connect_with_timeout(fd, res->ai_addr, res->ai_addrlen, timeout_ms, error_msg)) {
                double t_fail = now_ms();
                tcp_connect_ms = t_fail - t_start;
                ttfa_ms = t_fail - t_start;
                close(fd);
                fd = -1;
            } else {
                tcp_connect_ms = now_ms() - t_start;
            }
        } else {
            error_msg = "socket creation failed";
        }
        freeaddrinfo(res);
    }

    SSL* ssl = nullptr;
    if (fd >= 0) {
        ssl = SSL_new(ctx);
        SSL_set_fd(ssl, fd);

        in_addr ip_check{};
        if (inet_pton(AF_INET, verify_host.c_str(), &ip_check) == 1) {
            X509_VERIFY_PARAM_set1_ip_asc(SSL_get0_param(ssl), verify_host.c_str());
        } else {
            SSL_set_tlsext_host_name(ssl, verify_host.c_str());
            SSL_set1_host(ssl, verify_host.c_str());
        }

        if (saved_session) {
            if (SSL_set_session(ssl, saved_session) == 1) {
                ticket_presented = true;
            }
            SSL_SESSION_free(saved_session);
            saved_session = nullptr;
        }

        double t_hs0 = now_ms();
        if (SSL_connect(ssl) == 1) {
            tls_handshake_ms = now_ms() - t_hs0;
            session_reused = (SSL_session_reused(ssl) == 1);

            const char* grp = SSL_get0_group_name(ssl);
            if (grp) negotiated_group = grp;
            const char* ciph = SSL_get_cipher_name(ssl);
            if (ciph) cipher_name = ciph;

            double t_app0 = now_ms();
            int written = SSL_write(ssl, payload.data(), static_cast<int>(payload.size()));
            if (written == static_cast<int>(payload.size())) {
                char ack_buf[64];
                std::string reply;
                while (reply.find('\n') == std::string::npos && reply.size() < 64) {
                    int n = SSL_read(ssl, ack_buf, sizeof(ack_buf));
                    if (n <= 0) break;
                    reply.append(ack_buf, static_cast<size_t>(n));
                }
                double t_ack = now_ms();
                app_exchange_ms = t_ack - t_app0;
                ttfa_ms = t_ack - t_start;

                if (reply == "ACK\n") {
                    ack_received = true;
                    ok = true;
                } else {
                    error_msg = "unexpected server reply";
                }

                char drain[256];
                while (SSL_read(ssl, drain, sizeof(drain)) > 0) {}
            } else {
                double t_fail = now_ms();
                app_exchange_ms = t_fail - t_app0;
                ttfa_ms = t_fail - t_start;
                error_msg = "SSL_write failed";
            }

            tls_bytes_tx = BIO_number_written(SSL_get_wbio(ssl));
            tls_bytes_rx = BIO_number_read(SSL_get_rbio(ssl));
            SSL_shutdown(ssl);
        } else {
            double t_fail = now_ms();
            tls_handshake_ms = t_fail - t_hs0;
            ttfa_ms = t_fail - t_start;
            unsigned long err_code = ERR_get_error();
            char err_buf[256];
            if (err_code != 0) {
                ERR_error_string_n(err_code, err_buf, sizeof(err_buf));
                error_msg = err_buf;
            } else {
                error_msg = "SSL_connect failed";
            }
            tls_bytes_tx = BIO_number_written(SSL_get_wbio(ssl));
            tls_bytes_rx = BIO_number_read(SSL_get_rbio(ssl));
        }

        tcp_info tinfo{};
        socklen_t tlen = sizeof(tinfo);
        if (getsockopt(fd, IPPROTO_TCP, TCP_INFO, &tinfo, &tlen) == 0) {
            tcp_retrans = tinfo.tcpi_total_retrans;
            tcp_rtt_us = tinfo.tcpi_rtt;
        }

        SSL_free(ssl);
        close(fd);
    }

    if (saved_session) SSL_SESSION_free(saved_session);
    SSL_CTX_free(ctx);

    rusage ru{};
    getrusage(RUSAGE_SELF, &ru);
    double cpu_user_ms = ru.ru_utime.tv_sec * 1000.0 + ru.ru_utime.tv_usec / 1000.0;
    double cpu_sys_ms = ru.ru_stime.tv_sec * 1000.0 + ru.ru_stime.tv_usec / 1000.0;
    long peak_rss_kb = ru.ru_maxrss;

    std::cout << std::fixed << std::setprecision(3)
              << "{"
              << "\"ok\":" << (ok ? "true" : "false") << ","
              << "\"requested_groups\":\"" << json_escape(groups) << "\","
              << "\"negotiated_group\":\"" << json_escape(negotiated_group) << "\","
              << "\"cipher\":\"" << json_escape(cipher_name) << "\","
              << "\"psk_mode\":\"" << json_escape(psk_mode) << "\","
              << "\"payload_bytes\":" << payload_bytes << ","
              << "\"ticket_presented\":" << (ticket_presented ? "true" : "false") << ","
              << "\"ticket_identity_mismatch\":" << (ticket_identity_mismatch ? "true" : "false") << ","
              << "\"ticket_tampered\":" << (ticket_tampered ? "true" : "false") << ","
              << "\"verify_host\":\"" << json_escape(verify_host) << "\","
              << "\"session_reused\":" << (session_reused ? "true" : "false") << ","
              << "\"ticket_received\":" << (g_ticket.received ? "true" : "false") << ","
              << "\"ticket_saved\":" << (g_ticket.saved ? "true" : "false") << ","
              << "\"ticket_save_error\":\"" << json_escape(g_ticket.save_error) << "\","
              << "\"ticket_lifetime_sec\":" << g_ticket.lifetime_sec << ","
              << "\"ack_received\":" << (ack_received ? "true" : "false") << ","
              << "\"tcp_connect_ms\":" << tcp_connect_ms << ","
              << "\"tls_handshake_ms\":" << tls_handshake_ms << ","
              << "\"app_exchange_ms\":" << app_exchange_ms << ","
              << "\"ttfa_ms\":" << ttfa_ms << ","
              << "\"tls_bytes_tx\":" << tls_bytes_tx << ","
              << "\"tls_bytes_rx\":" << tls_bytes_rx << ","
              << "\"tcp_retrans\":" << tcp_retrans << ","
              << "\"tcp_rtt_us\":" << tcp_rtt_us << ","
              << "\"cpu_user_ms\":" << cpu_user_ms << ","
              << "\"cpu_sys_ms\":" << cpu_sys_ms << ","
              << "\"cpu_total_ms\":" << (cpu_user_ms + cpu_sys_ms) << ","
              << "\"peak_rss_kb\":" << peak_rss_kb << ","
              << "\"error\":\"" << json_escape(error_msg) << "\""
              << "}\n";

    return ok ? 0 : 1;
}
