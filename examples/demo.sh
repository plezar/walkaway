#!/bin/bash
set -eu
hostname
echo "JOB_ID=${JOB_ID:?}"
sleep 45
printf 'complete\n' > "walkaway-demo-$JOB_ID.txt"
test -s "walkaway-demo-$JOB_ID.txt"
