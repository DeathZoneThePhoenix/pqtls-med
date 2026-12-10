#include <arpa/inet.h>
#include <csignal>
#include <cstring>
#include <iostream>
#include <netinet/in.h>
#include <openssl/err.h>
#include <openssl/ssl.h>
#include <string>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

static void print_openssl_errors(const char* label) {
    std::cerr << "[server] OpenSSL error (" << label << "):\n";
    ERR_print_errors_fp(stderr);
}

int main(int argc, char* argv[]) {
    // 1. Default settings (can be overridden by command-line flags)
    int port = 4433;
    std::string cert_path = "certs/server.crt";
    std::string key_path = "certs/server.key";
    std::string groups = "X25519MLKEM768:X25519";
    std::string psk_mode = "psk_ke";
    long ticket_lifetime = 300;
    bool deny_resumption = false;
    bool quiet = false;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--port" && i + 1 < argc) port = std::stoi(argv[++i]);
        else if (arg == "--cert" && i + 1 < argc) cert_path = argv[++i];
        else if (arg == "--key" && i + 1 < argc) key_path = argv[++i];
        else if (arg == "--groups" && i + 1 < argc) groups = argv[++i];
        else if (arg == "--psk-mode" && i + 1 < argc) psk_mode = argv[++i];
        else if (arg == "--ticket-lifetime" && i + 1 < argc) ticket_lifetime = std::stol(argv[++i]);
        else if (arg == "--deny-resumption") deny_resumption = true;
        else if (arg == "--quiet") quiet = true;
    }

    // Ignore SIGPIPE so a sudden client disconnect never crashes the server
    std::signal(SIGPIPE, SIG_IGN);

    // 2. Create and configure the TLS 1.3 server context (SSL_CTX)
    SSL_CTX* ctx = SSL_CTX_new(TLS_server_method());
    if (!ctx) {
        print_openssl_errors("SSL_CTX_new");
        return 1;
    }

    // Lock strictly to TLS 1.3 and strictly disable 0-RTT early data
    SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION);
    SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION);
    SSL_CTX_set_max_early_data(ctx, 0);

    // Restrict allowed key-exchange groups (e.g., X25519MLKEM768:X25519)
    if (SSL_CTX_set1_groups_list(ctx, groups.c_str()) != 1) {
        print_openssl_errors("SSL_CTX_set1_groups_list");
        return 1;
    }

    // Load server passport (certificate) and secret private key
    if (SSL_CTX_use_certificate_file(ctx, cert_path.c_str(), SSL_FILETYPE_PEM) != 1 ||
        SSL_CTX_use_PrivateKey_file(ctx, key_path.c_str(), SSL_FILETYPE_PEM) != 1 ||
        SSL_CTX_check_private_key(ctx) != 1) {
        print_openssl_errors("certificate/key load");
        return 1;
    }

    // Configure session tickets and fixed resumption mode
    SSL_CTX_set_timeout(ctx, ticket_lifetime);
    if (deny_resumption) {
        SSL_CTX_set_num_tickets(ctx, 0);
        SSL_CTX_set_options(ctx, SSL_OP_NO_TICKET);
        SSL_CTX_set_session_cache_mode(ctx, SSL_SESS_CACHE_OFF);
    } else {
        SSL_CTX_set_num_tickets(ctx, 1); // Send exactly 1 ticket per handshake
        if (psk_mode == "psk_ke") {
            SSL_CTX_set_options(ctx, SSL_OP_ALLOW_NO_DHE_KEX | SSL_OP_PREFER_NO_DHE_KEX);
        }
    }

    // 3. Create a standard Linux TCP listening socket
    int listen_fd = socket(AF_INET, SOCK_STREAM, 0);
    if (listen_fd < 0) {
        perror("socket");
        return 1;
    }

    int opt = 1;
    setsockopt(listen_fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = INADDR_ANY;
    addr.sin_port = htons(static_cast<uint16_t>(port));

    if (bind(listen_fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) < 0) {
        perror("bind");
        close(listen_fd);
        return 1;
    }
    if (listen(listen_fd, 64) < 0) {
        perror("listen");
        close(listen_fd);
        return 1;
    }

    std::cout << "[server] Listening on port " << port
              << " | groups=" << groups
              << " | psk_mode=" << (deny_resumption ? "DENIED" : psk_mode)
              << " | ticket_lifetime=" << ticket_lifetime << "s" << std::endl;

    // 4. Main loop: accept one medical telemetry connection at a time
    uint64_t conn_count = 0;
    char buf[4096];

    while (true) {
        int client_fd = accept(listen_fd, nullptr, nullptr);
        if (client_fd < 0) continue;
        ++conn_count;

        // Bound per-client handshake/read/write time so stalled clients cannot hang the server (F08)
        timeval ctv{};
        ctv.tv_sec = 10;
        ctv.tv_usec = 0;
        setsockopt(client_fd, SOL_SOCKET, SO_RCVTIMEO, &ctv, sizeof(ctv));
        setsockopt(client_fd, SOL_SOCKET, SO_SNDTIMEO, &ctv, sizeof(ctv));

        SSL* ssl = SSL_new(ctx);
        SSL_set_fd(ssl, client_fd);

        if (SSL_accept(ssl) == 1) {
            // Read synthetic telemetry record until '\n'
            size_t total_rx = 0;
            bool got_newline = false;
            while (!got_newline && total_rx < 65536) {
                int n = SSL_read(ssl, buf, sizeof(buf));
                if (n <= 0) break;
                total_rx += static_cast<size_t>(n);
                for (int i = 0; i < n; ++i) {
                    if (buf[i] == '\n') {
                        got_newline = true;
                        break;
                    }
                }
            }

            // Send fixed 4-byte application acknowledgement
            const char* ack = "ACK\n";
            SSL_write(ssl, ack, 4);

            if (!quiet) {
                const char* grp = SSL_get0_group_name(ssl);
                std::cout << "[server] conn=#" << conn_count
                          << " reused=" << SSL_session_reused(ssl)
                          << " group=" << (grp ? grp : "none(psk_ke)")
                          << " rx_bytes=" << total_rx << std::endl;
            }
            SSL_shutdown(ssl);
        } else if (!quiet) {
            std::cerr << "[server] conn=#" << conn_count << " handshake FAILED" << std::endl;
        }

        SSL_free(ssl);
        close(client_fd);
    }

    close(listen_fd);
    SSL_CTX_free(ctx);
    return 0;
}
