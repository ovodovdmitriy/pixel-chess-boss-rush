#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
# In this isolated diagnostic only, -k ignores hostname mismatch for service name edge.
docker compose --profile test run --rm --no-deps --entrypoint sh waf-probe -ec '
test_code(){ code=$(curl -ksS -o /dev/null -w "%{http_code}" "$1"); echo "$code $1"; test "$code" = "$2"; }
test_code "https://edge:8443/api/hello?q=1%27%20OR%20%271%27%3D%271" 403
test_code "https://edge:8443/api/hello?q=%3Cscript%3Ealert%281%29%3C%2Fscript%3E" 403
for n in 1 2 3 4 5 6 7 8; do test_code "https://edge:8443/api/hello" 200; done
test_code "https://edge:8443/api/hello" 429
'
code=$(docker compose --profile test run --rm --no-deps acl-probe -ksS -o /dev/null -w '%{http_code}' https://edge:8443/api/hello)
[ "$code" = 403 ] || { echo "FAIL ACL HTTP $code"; exit 1; }
echo 'PASS: SQLi, XSS, rolling limit and IP ACL'
