// ABI do nucleo Rust do Xadrez IA (xadrezia_core.dll).
// Todas as strings sao UTF-8; a saida e escrita em dst (ate cap bytes) e o
// tamanho total e retornado.
#pragma once
#include <cstddef>
#include <cstdint>

#ifdef __cplusplus
extern "C" {
#endif

typedef int32_t (*xa_perft_fn)(const uint8_t *fen, int32_t depth);
typedef int32_t (*xa_search_fn)(const uint8_t *fen, const uint8_t *label, int32_t time_ms, uint8_t *dst, size_t cap);
typedef int32_t (*xa_eval_fn)(const uint8_t *fen, uint8_t *dst, size_t cap);
typedef int32_t (*xa_legal_moves_fn)(const uint8_t *fen, uint8_t *dst, size_t cap);
typedef int32_t (*xa_position_fn)(const uint8_t *uci_moves, uint8_t *dst, size_t cap);
typedef int32_t (*xa_last_message_fn)(uint8_t *dst, size_t cap);
typedef int32_t (*xa_version_fn)(void);
typedef size_t (*xa_out_copy_fn)(uint8_t *dst, size_t cap);
typedef size_t (*xa_out_len_fn)(void);

#ifdef __cplusplus
}
#endif
