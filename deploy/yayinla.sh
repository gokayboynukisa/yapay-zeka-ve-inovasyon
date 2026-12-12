#!/usr/bin/env bash
# Depoyu takım sunucusuna kopyalar, kapsayıcıyı yeniden derler ve sağlık kontrolü yapar.
# "hack", ~/.ssh/config içinde tanımlı bir addır; sunucu adresi bu depoya yazılmaz.
#
#   deploy/yayinla.sh          yayınla
#   deploy/yayinla.sh --kuru   yalnızca neyin değişeceğini göster
set -euo pipefail

readonly SUNUCU="hack"
readonly HEDEF="/srv/hackathon/apps/sifir-kacak"

kuru=0
case "${1:-}" in
  "") ;;
  --kuru | --dry-run) kuru=1 ;;
  *)
    echo "Kullanım: $0 [--kuru]" >&2
    exit 2
    ;;
esac

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Dışlanan dosyalar --delete ile de silinmez: sunucudaki .env yerinde kalır.
# Sahiplik, izin ve tarih taşınmaz; sunucudaki ortak klasörün grup izinleri geçerlidir.
kopyala=(
  rsync -rlzc --delete --itemize-changes
  --include=.env.example --exclude='.env' --exclude='.env.*'
  --exclude=.git --exclude=.venv --exclude=node_modules --exclude=dist
  --exclude=__pycache__ --exclude=.pytest_cache --exclude=.DS_Store
  --exclude=/data/raw --exclude=/egitim
)

if ((kuru)); then
  "${kopyala[@]}" --dry-run ./ "$SUNUCU:$HEDEF/"
  echo "Kuru çalıştırma: sunucuda hiçbir şey değişmedi."
  exit 0
fi

"${kopyala[@]}" ./ "$SUNUCU:$HEDEF/"

ssh "$SUNUCU" bash -s -- "$HEDEF" <<'UZAK'
set -euo pipefail
cd "$1"
[ -f .env ] || echo "Uyarı: .env yok; ajan dil modeli olmadan çalışacak."
docker compose up -d --build --wait --wait-timeout 180 </dev/null || {
  docker compose logs --tail 40 api
  exit 1
}
curl -fsS --max-time 10 http://127.0.0.1:8000/api/health
echo
UZAK
echo "Yayında."
