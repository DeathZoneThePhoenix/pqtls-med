#include <arpa/inet.h>
#include <csignal>
#include <cstring>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <openssl/bio.h>
#include <openssl/err.h>
#include <openssl/pem.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#include <sstream>
#include <string>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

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

struct TicketCapture {
    std::string out_path;
    std::string peer_id;
    bool received = false;
    long lifetime_sec = 0;
};
static TicketCapture g_ticket;

static int on_new_session(SSL* /*ssl*/, SSL_SESSION* sess) {
    g_ticket.received = true;
    // Read the server's actual TLS 1.3 NewSessionTicket lifetime hint
    g_ticket.lifetime_sec = static_cast<long>(SSL_SESSION_get_ticket_lifetime_hint(sess));
    if (!g_ticket.out_path.empty()) {
        BIO* bio = BIO_new_file(g_ticket.out_path.c_str(), "w");
        if (bio) {
            PEM_write_bio_SSL_SESSION(bio, sess);
            BIO_free(bio);
            // Bind saved ticket to the authenticated server identity
            std::ofstream meta(g_ticket.out_path + ".meta", std::ios::trunc);
            if (meta) {
                meta << "peer_id=" << g_ticket.peer_id << "\n";
            }
        }
    }
    return 0;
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
        else if (arg == "--payload-bytes" && i + 1 < argc) payload_bytes = std::stoul(argv[++i]);
        else if (arg == "--timeout-ms" && i + 1 < argc) timeout_ms = std::stoi(argv[++i]);
    }
    if (verify_host.empty()) verify_host = host;
    g_ticket.out_path = ticket_out;
    g_ticket.peer_id = verify_host;

    std::signal(SIGPIPE, SIG_IGN);

    bool ok = false;
    bool ticket_presented = false;
    bool ticket_identity_mismatch = false;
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

    // Pre-load any saved ticket from disk BEFORE starting the network timer,
    // verifying it is bound to the exact authenticated server identity (verify_host).
    SSL_SESSION* saved_session = nullptr;
    if (!ticket_in.empty()) {
        std::string saved_peer_id;
        std::ifstream meta(ticket_in + ".meta");
        if (meta) {
            std::string line;
            while (std::getline(meta, line)) {
                if (line.rfind("peer_id=", 0) == 0) {
                    saved_peer_id = line.substr(8);
                }
            }
        }
        if (saved_peer_id.empty() || saved_peer_id != verify_host) {
            // Ticket belongs to a different server identity (or has no identity binding): refuse reuse
            std::ifstream fcheck(ticket_in);
            if (fcheck.good()) {
                ticket_identity_mismatch = true;
            }
        } else {
            BIO* bio = BIO_new_file(ticket_in.c_str(), "r");
            if (bio) {
                saved_session = PEM_read_bio_SSL_SESSION(bio, nullptr, nullptr, nullptr);
                BIO_free(bio);
            }
        }
    }

    // Resolve host and build payload BEFORE starting the connection timer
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
            timeval tv{};
            tv.tv_sec = timeout_ms / 1000;
            tv.tv_usec = (timeout_ms % 1000) * 1000;
            setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
            setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
            int nodelay = 1;
            setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &nodelay, sizeof(nodelay));

            // Start TTFA timer at the exact moment the TCP connection request begins
            t_start = now_ms();
            if (connect(fd, res->ai_addr, res->ai_addrlen) < 0) {
                double t_fail = now_ms();
                tcp_connect_ms = t_fail - t_start;
                ttfa_ms = t_fail - t_start;
                error_msg = std::string("TCP connect failed: ") + std::strerror(errno);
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
              << "\"verify_host\":\"" << json_escape(verify_host) << "\","
              << "\"session_reused\":" << (session_reused ? "true" : "false") << ","
              << "\"ticket_received\":" << (g_ticket.received ? "true" : "false") << ","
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
