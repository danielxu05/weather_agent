#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-.venv/bin/python}"
DRY_RUN=0
LIMIT=0
CHINA_ONLY=0

usage() {
  echo "Usage: scripts/backfill_world_golf_courses.sh [--dry-run] [--limit N] [--china-only]"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --limit)
      LIMIT="${2:?Missing value for --limit}"
      shift 2
      ;;
    --china-only)
      CHINA_ONLY=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

CENTERS=(
  "St Andrews|56.3398|-2.7967|35|GB|Scotland|Europe/London"
  "Algarve|37.0194|-7.9304|85|PT|Faro|Europe/Lisbon"
  "Lisbon Golf Coast|38.7223|-9.1393|85|PT|Lisbon|Europe/Lisbon"
  "Costa del Sol|36.5101|-4.8824|75|ES|Andalusia|Europe/Madrid"
  "Mallorca|39.6953|3.0176|65|ES|Balearic Islands|Europe/Madrid"
  "Tenerife|28.2916|-16.6291|65|ES|Canary Islands|Atlantic/Canary"
  "Dubai|25.2048|55.2708|70|AE|Dubai|Asia/Dubai"
  "Abu Dhabi|24.4539|54.3773|80|AE|Abu Dhabi|Asia/Dubai"
  "Belek|36.8620|31.0557|45|TR|Antalya|Europe/Istanbul"
  "Paphos|34.7720|32.4297|65|CY|Paphos|Asia/Nicosia"
  "Marrakech|31.6295|-7.9811|65|MA|Marrakech-Safi|Africa/Casablanca"
  "Pattaya|12.9236|100.8825|80|TH|Chon Buri|Asia/Bangkok"
  "Phuket|7.8804|98.3923|60|TH|Phuket|Asia/Bangkok"
  "Da Nang|16.0544|108.2022|80|VN|Da Nang|Asia/Ho_Chi_Minh"
  "Nha Trang|12.2388|109.1967|80|VN|Khanh Hoa|Asia/Ho_Chi_Minh"
  "Sanya|18.2528|109.5119|90|CN|Hainan|Asia/Shanghai"
  "Bali|-8.4095|115.1889|85|ID|Bali|Asia/Makassar"
  "Queenstown|-45.0312|168.6626|75|NZ|Otago|Pacific/Auckland"
  "Cape Town|-33.9249|18.4241|80|ZA|Western Cape|Africa/Johannesburg"
  "Johannesburg|-26.2041|28.0473|80|ZA|Gauteng|Africa/Johannesburg"
  "Mauritius|-20.3484|57.5522|80|MU||Indian/Mauritius"
  "Punta Cana|18.5601|-68.3725|70|DO|La Altagracia|America/Santo_Domingo"
  "La Romana|18.4300|-68.9728|60|DO|La Romana|America/Santo_Domingo"
  "Cancun and Riviera Maya|20.6296|-87.0739|95|MX|Quintana Roo|America/Cancun"
  "Los Cabos|22.8905|-109.9167|70|MX|Baja California Sur|America/Mazatlan"
  "Pebble Beach and Monterey|36.5689|-121.9506|55|US|CA|America/Los_Angeles"
  "Scottsdale|33.4942|-111.9261|75|US|AZ|America/Phoenix"
  "Palm Springs|33.8303|-116.5453|70|US|CA|America/Los_Angeles"
  "Las Vegas|36.1716|-115.1391|80|US|NV|America/Los_Angeles"
  "Maui|20.7984|-156.3319|75|US|HI|Pacific/Honolulu"
  "Orlando|28.5383|-81.3792|90|US|FL|America/New_York"
  "Miami|25.7617|-80.1918|75|US|FL|America/New_York"
  "Naples Florida|26.1420|-81.7948|65|US|FL|America/New_York"
  "Myrtle Beach|33.6891|-78.8867|80|US|SC|America/New_York"
  "Hilton Head|32.2163|-80.7526|55|US|SC|America/New_York"
  "Kiawah Island|32.6082|-80.0848|45|US|SC|America/New_York"
  "Pinehurst|35.1954|-79.4695|45|US|NC|America/New_York"
)

CHINA_CENTERS=(
  "Beijing|39.9042|116.4074|90|CN|Beijing|Asia/Shanghai"
  "Shanghai|31.2304|121.4737|90|CN|Shanghai|Asia/Shanghai"
  "Guangzhou|23.1291|113.2644|90|CN|Guangdong|Asia/Shanghai"
  "Shenzhen|22.5431|114.0579|80|CN|Guangdong|Asia/Shanghai"
  "Dongguan|23.0207|113.7518|70|CN|Guangdong|Asia/Shanghai"
  "Foshan|23.0215|113.1214|70|CN|Guangdong|Asia/Shanghai"
  "Chengdu|30.5728|104.0668|90|CN|Sichuan|Asia/Shanghai"
  "Chongqing|29.5630|106.5516|90|CN|Chongqing|Asia/Shanghai"
  "Hangzhou|30.2741|120.1551|80|CN|Zhejiang|Asia/Shanghai"
  "Suzhou|31.2989|120.5853|70|CN|Jiangsu|Asia/Shanghai"
  "Nanjing|32.0603|118.7969|80|CN|Jiangsu|Asia/Shanghai"
  "Wuhan|30.5928|114.3055|90|CN|Hubei|Asia/Shanghai"
  "Xi'an|34.3416|108.9398|80|CN|Shaanxi|Asia/Shanghai"
  "Tianjin|39.3434|117.3616|80|CN|Tianjin|Asia/Shanghai"
  "Qingdao|36.0671|120.3826|80|CN|Shandong|Asia/Shanghai"
  "Dalian|38.9140|121.6147|80|CN|Liaoning|Asia/Shanghai"
  "Shenyang|41.8057|123.4315|80|CN|Liaoning|Asia/Shanghai"
  "Kunming|25.0389|102.7183|90|CN|Yunnan|Asia/Shanghai"
  "Xiamen|24.4798|118.0894|70|CN|Fujian|Asia/Shanghai"
  "Haikou|20.0440|110.1999|80|CN|Hainan|Asia/Shanghai"
  "Sanya|18.2528|109.5119|90|CN|Hainan|Asia/Shanghai"
)

if [[ "$CHINA_ONLY" -eq 1 ]]; then
  CENTERS=("${CHINA_CENTERS[@]}")
fi

count=0
failures=0
for center in "${CENTERS[@]}"; do
  count=$((count + 1))
  if [[ "$LIMIT" -gt 0 && "$count" -gt "$LIMIT" ]]; then
    break
  fi

  IFS="|" read -r label lat lon radius country state timezone <<< "$center"
  echo "==> Backfilling golf courses near ${label}"

  args=(
    -m weather_agent.deploy backfill-golf-courses
    --center-label "$label"
    --center-lat "$lat"
    --center-lon "$lon"
    --radius-km "$radius"
    --default-state "$state"
    --country "$country"
    --timezone "$timezone"
  )
  if [[ "$DRY_RUN" -eq 1 ]]; then
    args+=(--dry-run)
  fi

  if ! "$PYTHON_BIN" "${args[@]}"; then
    failures=$((failures + 1))
    echo "Failed to backfill ${label}" >&2
  fi
done

if [[ "$failures" -gt 0 ]]; then
  echo "Completed with ${failures} failed center(s)." >&2
  exit 1
fi
