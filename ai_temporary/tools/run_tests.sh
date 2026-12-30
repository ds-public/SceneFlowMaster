#!/bin/sh
# 試験をファイルごとに分け、同時に実行する。時間のかかるファイルは、さらに分ける。1 つでも失敗すれば 1 を返す。
cd "$(dirname "$0")/../.." || exit 1
out=ai_temporary/test_logs
mkdir -p "$out"
pids=
for file in ai_temporary/tests/test_*.py; do
	name=$(basename "$file" .py)
	case $name in
		test_operations | test_saving) whole=5 ;;
		test_deploy) whole=2 ;;
		test_preview) whole=3 ;;
		test_window | test_session) whole=2 ;;
		test_flow_page | test_scene_page) whole=3 ;;
		test_flow_samples | test_scene_samples) whole=2 ;;
		*) whole=1 ;;
	esac
	part=1
	while [ $part -le $whole ]; do
		log=$name-$part
		.venv/Scripts/python.exe -m pytest -q "$file" --part "$part/$whole" > "$out/$log.log" 2>&1 &
		pids="$pids $!:$log"
		part=$((part + 1))
	done
done
failed=0
for item in $pids; do
	if wait "${item%%:*}"; then
		echo "${item#*:}: $(tail -n 1 "$out/${item#*:}.log")"
	else
		failed=1
		echo "${item#*:}: 失敗"
		tail -n "${LINES_SHOWN:-60}" "$out/${item#*:}.log"
	fi
done
exit $failed
