# 受け入れ試験

初版が、[要件定義](01-Requirements.md) と [仕様書](02-Specification.md) を満たしているかを確かめる方法と、残った問題を示す。実施した結果は [M10 実施記録](records/M10Results.md) と、ステートを加えた後の [ステートの実施記録](records/StateResults.md) に示す。

## 1. 全体の流れ

ゲーム（`ForestShop`）とツール（`TaskBoard`）の見本のそれぞれで、次の流れを通す。

| 順 | 行う側 | 内容 | 確かめる方法 |
| --- | --- | --- | --- |
| 1 | AI | CLI だけで、何もないフォルダから下書きを作る | `ai_temporary/tools/make_samples.py` |
| 2 | 人間 | 画面で新しいシーンと部品を加え、つなぎ、ロックする。`ForestShop` では、お店に新しいステートも加え、ステートグラフでつなぐ | `test_acceptance.py`。画面の部品への入力を、試験が代わりに行う |
| 3 | AI | ロックしたシーンを変えられず、ほかは変えられることを確かめて、作業を続ける。加えたステートは、CLI で調べて直し、`simulate` で進める | `test_acceptance.py` |
| 4 | 人間 | 画面から指示書を出力し、描き比べる | `test_acceptance.py` |
| 5 | AI | 指示書のとおりに Unity で実装し、遷移と画像を比べる | 下の手順 |

5 では、`ai_temporary/unity/` の検証用のプロジェクトを使う。Git に含めないため、この PC だけで行える。

1. `SFM_ACCEPTANCE` に空のフォルダを指定して `test_acceptance.py` を実行し、できた指示書を `ai_temporary/unity/Specification/` に置く。
2. Unity 6000.7.1f1 を画面なしで起動し、`SceneFlowSample.Editing.SampleFinish.All` を実行する。
3. `Result/` の `play.json`、`finish.json`、`compare.json` を調べる。`compare.json` には、ステートごとの画像も含む。

## 2. 仕様書と試験の対応

試験は `ai_temporary/tests/` にある。この表に、仕様書のすべての節と、実在する試験だけがあることは、`test_records.py` で確かめる。

| 仕様書 | 主な試験 | 人間の確認 |
| --- | --- | --- |
| 1.1 | `test_layout.py::test_variable_size`、`test_window.py::test_new_fixed_project`、`test_window.py::test_new_variable_project` | |
| 1.2 | `test_composing.py::test_snap`、`test_canvas_grid.py`、`test_operations.py::test_old_snap_is_dropped` | |
| 2.1 | `test_layout.py::test_rect_transform` | |
| 2.2 | `test_layout.py::test_children_follow_scale_then_rotation`、`test_layout.py::test_arrange`、`test_layout.py::test_scroll_area_starts_at_top_left` | |
| 2.3 | `test_drawing.py::test_order_opacity_and_visibility`、`test_drawing.py::test_disabled_reaches_children` | |
| 3.1 | `test_drawing.py::test_scene_order_and_backdrop`、`test_player.py::test_dialog_stack` | |
| 3.2 | `test_player.py::test_tabs_and_layout_group`、`test_player.py::test_kept_layout_stays_and_uses_new_override`、`test_player.py::test_blocking_layout_stops_everything_behind`、`test_player.py::test_front_layout_stays_operable` | |
| 3.3 | `test_player.py::test_dialog_stack`、`test_player.py::test_dialog_closes_before_new_layout`、`test_player.py::test_cancel_result`、`test_player.py::test_backdrop_click` | |
| 3.4 | `test_player.py::test_toast_queue`、`test_player.py::test_toast_replace_and_stack`、`test_notice_pages.py::test_every_toast_setting` | |
| 3.5 | `test_common_dialog.py`、`test_notice_pages.py` | |
| 3.6 | `test_states.py::test_show_rules`、`test_states.py::test_place_and_tweens`、`test_states.py::test_hidden_keeps_the_arrangement`、`test_states.py::test_frozen_parts`、`test_states.py::test_state_triggers`、`test_states.py::test_cancel_and_guides`、`test_states.py::test_state_problems` | |
| 3.7 | `test_states.py::test_shop_from_start_to_end`、`test_states.py::test_leave_then_enter`、`test_states.py::test_overlap`、`test_states.py::test_first_state_and_leaving`、`test_states.py::test_call_stack`、`test_states.py::test_go_back`、`test_states.py::test_focus_rules`、`test_states.py::test_layout_and_dialog` | |
| 4.1 | `test_composing.py::test_every_kind_can_be_added`、`test_tab_view.py`、`test_player.py::test_check_radio_and_disabled`、`test_player.py::test_long_press` | |
| 4.2 | `test_drawing.py::test_state_priority_falls_back_per_item`、`test_player.py::test_state_changes_gradually` | |
| 4.3 | `test_desk.py::test_style_states`、`test_scene_page.py::test_look_override_and_reset` | |
| 4.4 | `test_operations.py::test_prefabs`、`test_player.py::test_prefab_events` | |
| 4.5 | `test_data_pages.py`、`test_sample_shop.py`、`test_dataset.py`、`test_dataset_gui.py`、`test_tables.py`、`test_shop_tables.py`、`test_tab_view.py::test_index_is_kept`、`test_tab_view.py::test_unknown_index_and_guide`、`test_drawing.py::test_sample_value_is_shown`、`test_player.py::test_list_size_follows_items`、`test_player.py::test_list_items_fit_width` | |
| 4.6 | `test_golden.py::test_gallery`、`test_drawing.py::test_nine_slice_keeps_corners`、`test_drawing.py::test_wrap_keeps_words_and_brackets` | M4 の開始前に、見本の画像を承認 |
| 5.1 | `test_player.py::test_every_mode_switch`、`test_player.py::test_stick_pointer`、`test_player.py::test_stick_drags_and_scrolls`、`test_preview.py::test_modes_hide_the_mouse_cursor`、`test_player.py::test_slider`、`test_player.py::test_list_view`、`test_player.py::test_drop_down`、`test_player.py::test_text_input` | |
| 5.2 | `test_player.py::test_cancel_button`、`test_player.py::test_cancel_button_that_cannot_be_used`、`test_preview.py::test_right_button_is_cancel` | |
| 5.3 | `test_player.py::test_hover_then_direction_then_move`、`test_player.py::test_hover_focus_shows_cursor_only_on_parts` | |
| 5.4 | `test_player.py::test_auto_prefers_straight_line`、`test_player.py::test_wrap_and_explicit_navigation`、`test_player.py::test_initial_and_remember`、`test_player.py::test_list_edge`、`test_dataset.py::test_shared_between_scenes` | |
| 5.5 | `test_desk.py::test_inputs`、`test_preview.py::test_keys_repeat_and_are_released`、`test_preview.py::test_gamepad_names`、`test_input_guides.py::test_button_input`、`test_input_guides.py::test_switch_swaps_submit_and_cancel` | |
| 5.6 | `test_input_guides.py` | ゲームパッドの実機では未確認 |
| 6.1 | `test_player.py::test_input_trigger`、`test_player.py::test_runtime_event`、`test_player.py::test_timer_stops_behind_dialog` | |
| 6.2 | `test_player.py::test_result_runs_following_actions`、`test_player.py::test_branch_and_call_wait_for_human`、`test_player.py::test_close_all_and_leaving_drop_following_actions`、`test_player.py::test_quit`、`test_dataset.py::test_wearer_moves_around`、`test_test_data.py::test_every_result`、`test_test_data.py::test_failed_dialog_ends_the_sequence`、`test_test_data.py::test_failed_can_be_handled`、`test_test_data.py::test_arguments_do_not_change` | |
| 6.3 | `test_player.py::test_history`、`test_player.py::test_go_back_restores_layouts_and_position` | |
| 7.1 | `test_player.py::test_switch_at_each_moment`、`test_player.py::test_action_fade_overrides_project` | |
| 7.2 | `test_player.py::test_easing_matches_table`、`test_player.py::test_tween_values`、`test_dataset.py::test_leaving_parts_keep_their_words` | |
| 7.3 | `test_player.py::test_bgm`、`test_player.py::test_submit_sound_gives_way_to_play_se`、`test_preview_audio.py` | 音の聞こえ方は未確認 |
| 8 | `test_importing.py`、`test_drawing.py::test_supported_characters` | M1 の開始前に、付属のフォントを選択 |
| 9 | `test_test_data.py`、`test_data_pages.py::test_trials_in_the_preview`、`test_data_pages.py::test_exported_again`、`test_dataset_gui.py::test_result_is_chosen_in_the_preview`、`test_preview.py`、`test_player.py::test_start_from_layout_and_dialog` | 到達点 B、C |
| 10 | `test_operations.py::test_locked_scene`、`test_operations.py::test_locked_elements`、`test_saving.py::test_work_with_screen`、`test_window.py::test_forced_release` | |
| 11 | `test_saving.py::test_kill_at_every_file_change`、`test_saving.py::test_history`、`test_session.py::test_autosave_and_restore` | |
| 12 | `test_dataset.py::test_errors`、`test_dataset.py::test_warnings`、`test_dataset.py::test_every_row_is_measured`、`test_test_data.py::test_signatures`、`test_test_data.py::test_wrong_test_data`、`test_test_data.py::test_empty_list_is_asked_for`、`test_test_data.py::test_unused_parts_of_test_data`、`test_project.py::test_errors`、`test_project.py::test_warnings`、`test_project.py::test_warnings_can_be_suppressed`、`test_format.py::test_broken_documents` | |
| 13 | `test_deploy.py`、`test_test_data.py::test_deploy`、`test_acceptance.py` | |
| 14 | 初版で扱わないため、試験はない | |

ほかの仕様書は、次の試験で確かめる。

| 文書 | 試験 |
| --- | --- |
| [データ形式](03-DataFormat.md) | `test_format.py`。文書の中の JSON の例を、すべて照合する |
| [CLI 仕様](04-CliSpecification.md) | `test_cli.py`、`test_states.py::test_shop_commands`、`test_states.py::test_state_operations`、`test_deploy.py::test_every_command_and_operation_is_documented_and_tested` |
| [GUI 仕様](05-GuiSpecification.md) | `test_flow_page.py`、`test_scene_list.py`、`test_scene_groups.py`、`test_containers.py`、`test_scene_page.py`、`test_state_page.py`、`test_state_flow.py`、`test_state_containers.py`、`test_state_steps.py`、`test_prefab_page.py`、`test_desk.py`、`test_notice_pages.py`、`test_window.py`、`test_tips.py`、`test_gui_project.py` |
| [イージングの計算仕様](06-Easing.md) | `test_player.py::test_easing_matches_table` |
| [説明書](../Manual/index.html) | `test_manual.py`。リンクと、画面の言葉、コマンドを照合する |

## 3. 残った問題

「初版での扱い」は案であり、人間が決める。決めたら「決定」に書く。

### 3.1 人間が決めること

「決定」が未定のものは、今の動作を仮に決めている。

| 番号 | 内容 | 今の動作 | 案 | 決定 |
| --- | --- | --- | --- | --- |
| 1 | 画面の切り替えで暗転している間の、コンソール操作のカーソル | 暗転の間は隠す | 隠す | 隠す（2026-12-30） |
| 2 | ホイール 1 目盛りで動く量 | 画面の高さの 10 分の 1 | 今のまま | 今のまま（2026-12-30） |
| 3 | 整数倍でない拡大 | 既定のフォントがビットマップ系なら画素の形を保ち、ほかは滑らかにする | 今のまま | 今のまま（2026-12-30） |
| 4 | ツールのライセンス | SpriteMaster、EventSceneMaster と同じ MIT ライセンス（DS-Works）とした | 今のまま | 今のまま（2026-12-30） |
| 5 | 初版の版の番号 | `0.1.0` | 今のまま | 今のまま（2026-12-30） |

### 3.2 実際の機器での確認

自動の試験では確かめられない。人間が行う。

| 番号 | 内容 | 初版での扱い（案） | 決定 |
| --- | --- | --- | --- |
| 6 | 実際のウィンドウでの、マウス、ホイール、ドラッグの操作感 | 初版の前に確認 | 確認済み。操作感に問題なし（2026-12-30） |
| 7 | BGM と SE の聞こえ方、鳴り始めの遅れ、BGM の継ぎ目 | 初版の前に確認 | 後で確認。改良を重ね、版が `1.0.0` 程度に達してから行う（2026-12-30） |
| 8 | ゲームパッドでの操作と、割り当ての入力 | 初版の前に確認 | 後で確認。改良を重ね、版が `1.0.0` 程度に達してから行う（2026-12-30） |
| 9 | 日本語の変換を使った、プレビューでの文字の入力 | 初版の前に確認 | 後で確認。改良を重ね、版が `1.0.0` 程度に達してから行う（2026-12-30） |
| 10 | エクスプローラーからのドラッグと、別のウィンドウへの貼り付け | 初版の前に確認 | 後で確認。改良を重ね、版が `1.0.0` 程度に達してから行う（2026-12-30） |
| 11 | 色を選ぶ画面を開いた後の、レジストリの内容。戻す処理は、試験したファイルを選ぶ画面と同じもの | 初版の前に確認 | 確認済み。色を登録して閉じた後も、記録は残らない（2026-12-30） |

### 3.3 機能の限界

| 番号 | 内容 | 初版での扱い（案） | 決定 |
| --- | --- | --- | --- |
| 12 | リストの項目を、リストの幅に合わせて伸ばせない。解像度可変で広げると、右側が空く | 後の版 | 対応した。`fitItems` で選べる（2026-12-30） |
| 13 | スタイルの画像を、部品の側だけで「なし」にできない。画像の色を透明にすれば隠せる | このまま | このまま（2026-12-30） |
| 14 | 自動の移動先が、少し右にある上の部品になることがある。移動先を指定すれば防げる | このまま | このまま（2026-12-30） |
| 15 | 見本に出てこない機能（`LongPress`、`ScrollArea`、`Grid`、縦の `Slider`、トーストの `Replace`、ステートの `overlap` と `onReturn` の `Last` など）は、Unity での実装を確かめていない。プレビューでは試験している | 後で確認 | 後で確認（2026-12-30） |
| 16 | Godot と Unreal Engine での実装 | 後で確認（2026-12-30 決定） | 将来行う |
