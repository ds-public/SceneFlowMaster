#!/bin/sh
# 試験をファイルごとに分け、同時に実行する。時間のかかるファイルは、さらに分ける。1 つでも失敗すれば 1 を返す。
# 同時に実行する数は、メモリを使い切らないように抑える（JOBS で変えられる）。
cd "$(dirname "$0")/../.." || exit 1
out=ai_temporary/test_logs
mkdir -p "$out"
rm -f "$out"/*.log "$out"/*.failed
for file in ai_temporary/tests/test_*.py; do
	name=$(basename "$file" .py)
	case $name in
		test_operations | test_saving) whole=5 ;;
		test_deploy | test_data_pages) whole=2 ;;
		test_preview | test_dataset_gui) whole=3 ;;
		test_window | test_session) whole=2 ;;
		test_flow_page | test_scene_page | test_desk) whole=3 ;;
		test_flow_samples | test_scene_samples | test_acceptance) whole=2 ;;
		*) whole=1 ;;
	esac
	part=1
	while [ $part -le $whole ]; do
		echo "$name $part $whole"
		part=$((part + 1))
	done
done | xargs -P "${JOBS:-14}" -L 1 sh -c '
	log=$0-$1
	.venv/Scripts/python.exe -m pytest -q "ai_temporary/tests/$0.py" --part "$1/$2" > "ai_temporary/test_logs/$log.log" 2>&1 || touch "ai_temporary/test_logs/$log.failed"
'
for log in "$out"/*.log; do
	name=$(basename "$log" .log)
	if [ -e "$out/$name.failed" ]; then
		echo "$name: 失敗"
		tail -n "${LINES_SHOWN:-60}" "$log"
	else
		echo "$name: $(tail -n 1 "$log")"
	fi
done
! ls "$out"/*.failed > /dev/null 2>&1
