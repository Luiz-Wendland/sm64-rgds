// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef BANANA_MENU_H
#define BANANA_MENU_H

#include <stdint.h>
#include <SDL2/SDL.h>
#include <ultra64.h>
#include "banana_render_stats.h"

enum { BANANA_RESOLUTION_COUNT = 4, BANANA_PERF_WIDTH = 208, BANANA_PERF_HEIGHT = 116 };
extern const struct BananaResolution {
    unsigned width, height;
    const char *label;
} banana_resolutions[BANANA_RESOLUTION_COUNT];

enum { BANANA_WAKE=1, BANANA_QUIT=2 };
void banana_runtime_init(void);
unsigned banana_runtime_poll(void);
int banana_video_ready(void);
int banana_video_take_redraw(void);
void banana_menu_suspend(void);
void banana_menu_controller_changed(void);
void banana_menu_resume(void);
void banana_menu_shutdown(void);
void banana_menu_panel_lost(void);
void banana_ui_resume(void);
void banana_ui_shutdown(void);
void banana_audio_pause(int paused);
void banana_audio_resume(int menu_open);
void banana_audio_event(const SDL_Event *event);
void banana_audio_retry(void);
void banana_controller_refresh(void);
void banana_controller_resume(void);
int banana_controller_rumble_available(void);
void banana_controller_stop_rumble(void);
void banana_frame_rate_changed(void);
void banana_profile_set_overlay(unsigned mode);
unsigned banana_profile_overlay_lines(char lines[6][48]);
int banana_menu_event(const SDL_Event *event);
int banana_menu_tick(void);
void banana_menu_filter_pad(OSContPad *pad);
void banana_menu_draw(uint32_t *pixels);
void banana_ui_label(uint32_t *,int,int,int,int,const char *,uint32_t);
int banana_ui_text_width(const char *);
int banana_menu_dirty(void);
int banana_menu_is_open(void);
int banana_menu_overlay_kind(void); /* 0 none, 1 Settings hint, 2 menu */
void banana_perf_step(void);
void banana_perf_swap(void);
void banana_perf_bottom(void);
/* Opt-in read-only P0 telemetry, independent of the existing FPS overlay. */
extern int banana_profile_enabled;
void banana_profile_logic_begin(void);
void banana_profile_logic_end(void);
void banana_profile_pause(void);
void banana_profile_interpolated(void);
uint64_t banana_profile_now(void);
static inline uint64_t banana_profile_stamp(void) {
    return banana_profile_enabled ? banana_profile_now() : 0;
}
void banana_profile_swap_done(uint64_t start);
void banana_profile_wait_done(uint64_t start);
void banana_profile_bottom_done(uint64_t start);
void banana_profile_bottom_write(uint64_t bytes);
void banana_profile_ui_compose(int background,unsigned pixels);
void banana_profile_map(int hit);
void banana_profile_input(unsigned buttons,int x,int y,int ex,int ey);
void banana_profile_audio(int queued);
const uint32_t *banana_perf_pixels(int *changed);
int banana_render_validate_resolution(unsigned preset);
void banana_render_cancel_resolution(void);
void banana_render_set_dither(unsigned mode);
void banana_render_logic_tick(void);

#endif
