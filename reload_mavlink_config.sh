#!/usr/bin/env bash

set -Eeuo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python_bin="/usr/bin/python3"
configure_script="${project_root}/scripts/configure_mavlink_router.py"
flight_config="${project_root}/configs/flight/jetson_pixhawk6c.yaml"

if [[ "$(uname -s)" != "Linux" ]]; then
    echo "ERROR: this reload script must run on the Jetson/Linux host." >&2
    exit 2
fi

if [[ ! -x "${python_bin}" ]]; then
    echo "ERROR: verified Jetson Python is unavailable: ${python_bin}" >&2
    exit 2
fi

if [[ ! -f "${configure_script}" || ! -f "${flight_config}" ]]; then
    echo "ERROR: run the script from a complete synchronized project checkout." >&2
    exit 2
fi

echo "[FLIGHT] Validating and previewing the single-source MAVLink configuration..."
"${python_bin}" "${configure_script}" --config "${flight_config}"

echo
echo "[FLIGHT] Applying the configuration will briefly interrupt QGC and MAVLink clients."
echo "[FLIGHT] Confirm that Pixhawk is DISARMED and no FlightController task is running."
printf "Type DISARMED to apply and reload mavlink-router: "
if ! IFS= read -r confirmation; then
    echo >&2
    echo "ERROR: interactive confirmation is required." >&2
    exit 2
fi

if [[ "${confirmation}" != "DISARMED" ]]; then
    echo "CANCELLED: configuration was not applied and the service was not restarted."
    exit 2
fi

"${python_bin}" "${configure_script}" \
    --config "${flight_config}" \
    --apply \
    --confirm-disarmed

echo
echo "[FLIGHT] Post-apply service state:"
systemctl is-enabled mavlink-router.service
systemctl is-active mavlink-router.service
echo "[FLIGHT] Reload completed. Confirm QGC reconnects before starting FlightController."
