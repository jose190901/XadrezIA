// Xadrez IA - motor C++ (benchmark, perft e ponte para o nucleo Rust).
//
// Uso:
//   xadrezia_cpp.exe perft [profundidade] [fen]
//   xadrezia_cpp.exe bench [label] [ms] [fen]
//   xadrezia_cpp.exe eval [fen]
//   xadrezia_cpp.exe moves [fen]
//
// Carrega xadrezia_core.dll (Rust) dinamicamente, sem dependencia de import lib.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "xadrezia_core.h"

#ifdef _WIN32
#include <windows.h>
#define XA_LOAD(name) LoadLibraryA(name)
#define XA_SYM(h, sym) GetProcAddress(static_cast<HMODULE>(h), sym)
#else
#include <dlfcn.h>
#define XA_LOAD(name) dlopen(name, RTLD_NOW)
#define XA_SYM(h, sym) dlsym(h, sym)
#endif

namespace {

std::string last_error;

bool fail(const std::string &msg) {
    std::fprintf(stderr, "erro: %s\n", msg.c_str());
    return false;
}

const char *base_name(const char *path) {
    const char *a = std::strrchr(path, '/');
    const char *b = std::strrchr(path, '\\');
    const char *p = a > b ? a : b;
    return p ? p + 1 : path;
}

std::string dir_of(const char *path) {
    const char *a = std::strrchr(path, '/');
    const char *b = std::strrchr(path, '\\');
    const char *p = a > b ? a : b;
    return p ? std::string(path, static_cast<size_t>(p - path)) : std::string(".");
}

}  // namespace

int main(int argc, char **argv) {
    std::string exe_dir = dir_of(argv[0]);
    std::vector<std::string> candidates = {
        "xadrezia_core.dll",
        exe_dir + "\\xadrezia_core.dll",
        exe_dir + "\\..\\rust\\xadrezia_core.dll",
        exe_dir + "\\..\\..\\engines\\rust\\xadrezia_core.dll",
    };
    void *lib = nullptr;
    for (const auto &c : candidates) {
        lib = XA_LOAD(c.c_str());
        if (lib) break;
    }
    if (!lib) return fail("nao encontrei xadrezia_core.dll (compile o crate em engines/rust)") ? 0 : 1;

    auto perft = reinterpret_cast<xa_perft_fn>(XA_SYM(lib, "xa_perft"));
    auto search = reinterpret_cast<xa_search_fn>(XA_SYM(lib, "xa_search"));
    auto eval = reinterpret_cast<xa_eval_fn>(XA_SYM(lib, "xa_eval"));
    auto legal = reinterpret_cast<xa_legal_moves_fn>(XA_SYM(lib, "xa_legal_moves"));
    auto last_msg = reinterpret_cast<xa_last_message_fn>(XA_SYM(lib, "xa_last_message"));
    auto version = reinterpret_cast<xa_version_fn>(XA_SYM(lib, "xa_version"));
    auto out_copy = reinterpret_cast<xa_out_copy_fn>(XA_SYM(lib, "xa_out_copy"));
    if (!perft || !search || !eval || !legal || !last_msg || !version || !out_copy) {
        return fail("simbolos ausentes em xadrezia_core.dll") ? 0 : 1;
    }

    std::string cmd = argc > 1 ? argv[1] : "bench";
    std::string fen = argc > 3 ? argv[3] : "";
    std::vector<uint8_t> buf(1 << 20, 0);

    auto version_str = [&]() {
        version();
        out_copy(buf.data(), buf.size());
        return std::string(reinterpret_cast<char *>(buf.data()));
    };

    if (cmd == "version") {
        std::printf("%s (motor C++)\n", version_str().c_str());
        return 0;
    }

    if (cmd == "perft") {
        int depth = argc > 2 ? std::atoi(argv[2]) : 4;
        auto t0 = std::chrono::steady_clock::now();
        int32_t leaves = perft(reinterpret_cast<const uint8_t *>(fen.c_str()), depth);
        auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count();
        if (leaves < 0) {
            last_msg(buf.data(), buf.size());
            return fail(std::string(reinterpret_cast<char *>(buf.data()))) ? 0 : 1;
        }
        std::printf("perft(%d) = %d nos em %lld ms (%.0f nos/s)\n", depth, leaves, static_cast<long long>(ms),
                    ms > 0 ? leaves * 1000.0 / static_cast<double>(ms) : 0.0);
        return 0;
    }

    if (cmd == "eval") {
        if (eval(reinterpret_cast<const uint8_t *>(fen.c_str()), buf.data(), buf.size()) < 0)
            return fail("falha no eval") ? 0 : 1;
        std::printf("%s\n", reinterpret_cast<char *>(buf.data()));
        return 0;
    }

    if (cmd == "moves") {
        if (legal(reinterpret_cast<const uint8_t *>(fen.c_str()), buf.data(), buf.size()) < 0)
            return fail("falha em legal_moves") ? 0 : 1;
        std::printf("%s\n", reinterpret_cast<char *>(buf.data()));
        return 0;
    }

    if (cmd == "bench") {
        std::string label = argc > 2 ? argv[2] : "expert";
        int ms = argc > 4 ? std::atoi(argv[4]) : 1000;
        const char *positions[] = {
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
            "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
            "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        };
        auto t0 = std::chrono::steady_clock::now();
        std::uint64_t nodes = 0;
        int count = 0;
        for (const char *pos : positions) {
            if (search(reinterpret_cast<const uint8_t *>(pos), reinterpret_cast<const uint8_t *>(label.c_str()), ms,
                       buf.data(), buf.size()) < 0)
                return fail("falha na busca") ? 0 : 1;
            std::printf("%s\n", reinterpret_cast<char *>(buf.data()));
            ++count;
        }
        auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count();
        (void)nodes;
        std::printf("bench: %d posicoes, label=%s, %lld ms no total\n", count, label.c_str(), static_cast<long long>(elapsed));
        return 0;
    }

    std::printf("XadrezIA C++ (%s)\nComandos: perft [prof] [fen] | bench [label] [ms] [fen] | eval [fen] | moves [fen] | version\n",
                base_name(argv[0]));
    return 0;
}
