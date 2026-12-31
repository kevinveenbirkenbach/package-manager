#!/bin/sh
sleep 600 &
echo "$! $$" >"${PID_FILE}"
wait
