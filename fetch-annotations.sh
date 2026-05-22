#!/usr/bin/env zsh

curl 'https://read.amazon.com/service/mobile/reader/getAnnotations?asin=B002IPZJ60&revision=2655015a&guid=CR%21C3QPRMBJC10PK1EFHPR2WVM0J0FV%3A2655015A%2CCR%21K6YGPBQDRX6VHD1MKC6V6005CWVW&clientVersion=20000100' \
  -H 'User-Agent: Mozilla/5.0 (X11; Linux x86_64; rv:144.0) Gecko/20100101 Firefox/144.0' \
  -H 'Accept: */*' \
  -H 'Accept-Language: en-US,en;q=0.5' \
  -H 'Accept-Encoding: gzip, deflate, br, zstd' \
  -H 'Referer: https://read.amazon.com/?asin=B002IPZJ60&ref_=kwl_kr_iv_rec_1' \
  -H 'Sec-GPC: 1' \
  -H 'Connection: keep-alive' \
  -H 'Sec-Fetch-Dest: empty' \
  -H 'Sec-Fetch-Mode: cors' \
  -H 'Sec-Fetch-Site: same-origin' \
  -H 'Priority: u=4' \
  -H 'Pragma: no-cache' \
  -H 'Cache-Control: no-cache' \
  -H 'TE: trailers' | jq
