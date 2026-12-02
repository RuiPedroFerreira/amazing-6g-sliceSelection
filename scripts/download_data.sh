#!/usr/bin/env bash
# Descarrega os datasets para data/ e verifica-os contra data/MANIFEST.csv.
#
# Uso: scripts/download_data.sh [--manual] [--register] [dataset ...]
#   datasets: os da 1.ª coluna de scripts/sources.csv (por omissão, todos)
#   --manual    nunca descarrega; só verifica os ficheiros já copiados
#   --register  acrescenta ao manifesto um ficheiro já presente que lá não esteja
#
# Um ficheiro que já existe nunca é substituído: só se verifica o SHA-256.
#
# Milan (Harvard Dataverse): o download automático responde ao guestbook com o
# email de DATAVERSE_EMAIL, que é enviado ao Dataverse e não é gravado. Sem a
# variável, o ficheiro tem de ser descarregado à mão.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
data="${SLICESEL_DATA_DIR:-$root/data}"
sources="${SLICESEL_SOURCES:-$root/scripts/sources.csv}"
manifest="$data/MANIFEST.csv"

manual=0
register=0
wanted=()
for arg in "$@"; do
  case "$arg" in
    --manual) manual=1 ;;
    --register) register=1 ;;
    -h | --help) sed -n '2,/^set /{/^set /!p}' "$0"; exit 0 ;;
    -*) echo "opção desconhecida: $arg" >&2; exit 2 ;;
    *) wanted+=("$arg") ;;
  esac
done

for name in ${wanted[@]+"${wanted[@]}"}; do
  if ! tail -n +2 "$sources" | cut -d, -f1 | grep -qxF -- "$name"; then
    echo "dataset desconhecido: $name" >&2
    exit 2
  fi
done

selected() {
  [ ${#wanted[@]} -eq 0 ] && return 0
  printf '%s\n' "${wanted[@]}" | grep -qxF -- "$1"
}

expected_sha() {
  [ -f "$manifest" ] || return 0
  awk -F, -v file="$1" '{ sub(/\r$/, "") } $1 == file { print $5 }' "$manifest"
}

sha_of() { sha256sum "$1" | cut -d' ' -f1; }

record() { # file source url sha license
  mkdir -p "$data"
  [ -f "$manifest" ] || printf 'file,source,url,date,sha256,license\n' >"$manifest"
  printf '%s,%s,%s,%s,%s,%s\n' "$1" "$2" "$3" "$(date -u +%F)" "$4" "$5" >>"$manifest"
}

fetch() { # url destino
  curl --fail --silent --show-error --location --retry 3 --output "$2" "$1"
}

fetch_dataverse() { # url destino
  local body response signed
  body="$(python3 -I -c 'import json, os
print(json.dumps({"guestbookResponse": {"email": os.environ["DATAVERSE_EMAIL"]}}))')"
  # o corpo vai por stdin para o email não aparecer na lista de processos
  response="$(printf '%s' "$body" | curl --fail --silent --show-error \
    -H 'Content-Type: application/json' --data-binary @- "$1?signed=true")" || return 1
  signed="$(printf '%s' "$response" | python3 -I -c 'import json, sys
print(json.load(sys.stdin)["data"]["signedUrl"])')" || return 1
  case "$signed" in
    http://* | https://*) fetch "$signed" "$2" ;;
    *) return 1 ;;
  esac
}

failed=0
fail() {
  echo "ERRO  $*" >&2
  failed=1
}

while IFS=, read -r dataset file source url license <&3; do
  license="${license%$'\r'}"
  selected "$dataset" || continue
  target="$data/$file"
  expected="$(expected_sha "$file")"
  method=fetch
  case "$url" in
    dataverse:*) url="${url#dataverse:}"; method=fetch_dataverse ;;
  esac

  if [ -f "$target" ]; then
    actual="$(sha_of "$target")"
    if [ -n "$expected" ]; then
      if [ "$actual" = "$expected" ]; then
        echo "OK    $file"
      else
        fail "$file: SHA-256 diferente do manifesto (esperado $expected, obtido $actual)"
      fi
    elif [ "$register" -eq 1 ]; then
      record "$file" "$source" "$url" "$actual" "$license"
      echo "REG   $file"
    else
      fail "$file: existe mas não está no manifesto; confirme a origem e use --register"
    fi
    continue
  fi

  if [ "$manual" -eq 1 ]; then
    fail "$file: falta; descarregar de $url para $target"
    continue
  fi
  if [ "$method" = fetch_dataverse ] && [ -z "${DATAVERSE_EMAIL:-}" ]; then
    fail "$file: falta; definir DATAVERSE_EMAIL ou descarregar à mão de $url para $target"
    continue
  fi

  mkdir -p "$(dirname "$target")"
  echo "GET   $file"
  if ! "$method" "$url" "$target.part"; then
    rm -f "$target.part"
    fail "$file: o download falhou"
    continue
  fi
  actual="$(sha_of "$target.part")"
  if [ -n "$expected" ] && [ "$actual" != "$expected" ]; then
    rm -f "$target.part"
    fail "$file: SHA-256 do download diferente do manifesto; descartado"
    continue
  fi
  mv "$target.part" "$target"
  [ -n "$expected" ] || record "$file" "$source" "$url" "$actual" "$license"
  echo "OK    $file"
done 3< <(tail -n +2 "$sources")

exit "$failed"
