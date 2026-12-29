"""Управление параметром «включать сервер после пропадания питания» (AC Power Loss).

Windows 10/Server 2016 не предоставляет универсального API для изменения
CMOS/BIOS-настроек. Каждый производитель сервера даёт свой путь:

  * Dell PowerEdge (iDRAC, DCIM) — WMI root\\dcim\\sysman
      DCIM_BIOSService.SetBIOSAttributes, атрибут «Restore on AC Power Loss»
  * HPE ProLiant (iLO) — WMI root\\hp\\InstrumentedBIOS
      HP_BIOSSettingInterface.SetBIOSSetting, имя «Power-On Delay»/«AC Input Power»
  * Lenovo ThinkSystem — WMI root\\wmi Lenovo_BiosSetting / Lenovo_SetBiosSetting
  * Остальные — через IPMI (ipmitool) или Redfish API (iDRAC/iLO/Supermicro)
  * Обычные ПК/ноутбуки — эта настройка в BIOS Setup (F2/Del), из ОС недоступна.

Утилита определяет производителя, пытается прочитать/записать параметр, а при
недоступности выдаёт точные рекомендации (пункт меню BIOS, утилита, ссылка).
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field


# --------------------------------------------------------------------------- #
#  Имена параметра по производителям (для инструкций и API)
# --------------------------------------------------------------------------- #
# Dell iDRAC / PowerEdge
DELL_ATTR = "Restore on AC Power Loss"
DELL_ATTR_ALT = "PowerManagementSettings"   # косвенный параметр
# HPE ProLiant (iLO)
HPE_ATTR = "Power-On Delay"
HPE_ATTR_AC = "AC Input Power"
# Lenovo
LENOVO_ATTR = "After Power Loss"
# Supermicro / AMI
SUPERMICRO_ATTR = "Restore on AC Power Loss"


# --------------------------------------------------------------------------- #
#  Результат проверки
# --------------------------------------------------------------------------- #
@dataclass
class Vendor:
    """Информация о сервере/производителе."""
    manufacturer: str = ""     # Dell Inc., HP, Lenovo ...
    model: str = ""            # PowerEdge R640 ...
    bios_version: str = ""
    family: str = "unknown"    # dell | hpe | lenovo | supermicro | other
    is_server: bool = False    # похоже на сервер (PowerEdge/ProLiant/ThinkSystem...)


@dataclass
class SettingState:
    """Состояние параметра."""
    found: bool = False             # удалось ли прочитать
    enabled: bool | None = None     # True=включено (Power On), False=выключено
    value: str = ""                 # сырое значение (On/Off/Last/…)
    source: str = ""                # источник (WMI/Redfish/…)
    error: str = ""                 # ошибка чтения
    can_change: bool = False        # можно ли изменить из ОС
    how: str = ""                   # как читалось/менялось


@dataclass
class Diagnosis:
    """Итог проверки."""
    vendor: Vendor = field(default_factory=Vendor)
    state: SettingState = field(default_factory=SettingState)
    reasons: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    admin: bool = False


# --------------------------------------------------------------------------- #
#  Утилиты
# --------------------------------------------------------------------------- #
def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def _run_ps(script: str, timeout: int = 40) -> tuple[int, str, str]:
    """Запускает PowerShell-скрипт и возвращает (rc, stdout, stderr)."""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode, (res.stdout or "").strip(), (res.stderr or "").strip()
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


# --------------------------------------------------------------------------- #
#  Определение производителя
# --------------------------------------------------------------------------- #
def detect_vendor() -> Vendor:
    """Определяет производителя и семейство (Dell/HPE/Lenovo/Supermicro/other)."""
    v = Vendor()
    script = (
        "$cs = Get-CimInstance Win32_ComputerSystem; "
        "$bios = Get-CimInstance Win32_BIOS; "
        "$v = [ordered]@{"
        "manufacturer=[string]$cs.Manufacturer; "
        "model=[string]$cs.Model; "
        "bios_version=[string]$bios.SMBIOSBIOSVersion "
        "}; $v | ConvertTo-Json -Compress"
    )
    rc, out, err = _run_ps(script)
    if rc == 0 and out:
        try:
            data = json.loads(out)
            v.manufacturer = str(data.get("manufacturer") or "").strip()
            v.model = str(data.get("model") or "").strip()
            v.bios_version = str(data.get("bios_version") or "").strip()
        except json.JSONDecodeError:
            pass

    low = (v.manufacturer + " " + v.model).lower()
    if "dell" in low or "poweredge" in low or "precision" in low:
        v.family = "dell"
    elif ("hp" in low or "hewlett" in low or "proliant" in low
          or "hpe" in low or "synergy" in low or "microserver" in low):
        v.family = "hpe"
    elif "lenovo" in low or "thinksystem" in low or "thinkcentre" in low:
        v.family = "lenovo"
    elif "supermicro" in low or "super micro" in low:
        v.family = "supermicro"
    else:
        v.family = "other"

    # Признаки серверной платформы
    srv_words = ("poweredge", "proliant", "thinksystem", "supermicro",
                 "server", "synergy", "blade")
    v.is_server = any(w in low for w in srv_words) or v.family in (
        "dell", "hpe", "lenovo", "supermicro"
    )
    return v


# --------------------------------------------------------------------------- #
#  Чтение/запись через WMI по вендору (PowerShell CIM)
# --------------------------------------------------------------------------- #
def _ps_wmi_dell_read() -> tuple[bool, str, str]:
    """Dell: DCIM_BIOSEnumeration / DCIM_BIOSString для Restore on AC Power Loss."""
    ps = r'''
$ErrorActionPreference = 'Stop'
try {
  $ns = 'root/dcim/sysman'
  $attrs = Get-CimInstance -Namespace $ns -ClassName DCIM_BIOSEnumeration -ErrorAction Stop |
    Where-Object { $_.AttributeName -eq 'Restore on AC Power Loss' }
  if ($attrs) {
    $a = $attrs | Select-Object -First 1
    "$($a.AttributeName)|$($a.CurrentValue)|$($a.PossibleValues -join ',')"
  } else {
    # попробуем BIOSString
    $s = Get-CimInstance -Namespace $ns -ClassName DCIM_BIOSString -ErrorAction Stop |
      Where-Object { $_.AttributeName -eq 'Restore on AC Power Loss' } |
      Select-Object -First 1
    if ($s) { "$($s.AttributeName)|$($s.CurrentValue)|" } else { "NOTFOUND|" }
  }
} catch { "ERR|$($_.Exception.Message)" }
'''
    rc, out, err = _run_ps(ps)
    if rc == 0 and "|" in out:
        parts = out.split("|", 2)
        if parts[0] == "NOTFOUND":
            return False, "", "атрибут не найден в DCIM"
        if parts[0] == "ERR":
            return False, "", parts[1]
        return True, parts[1] if len(parts) > 1 else "", parts[0]
    return False, "", err or "WMI Dell недоступен"


def _ps_wmi_dell_write(value: str) -> tuple[bool, str]:
    """Dell: SetBIOSAttributes через DCIM_BIOSService."""
    ps = f'''
$ErrorActionPreference = 'Stop'
try {{
  $svc = Get-CimInstance -Namespace 'root/dcim/sysman' -ClassName DCIM_BIOSService -ErrorAction Stop |
    Select-Object -First 1
  if (-not $svc) {{ 'NOTFOUND'; exit }}
  $res = Invoke-CimMethod -InputObject $svc -MethodName SetBIOSAttributes -Arguments @{{
    AttributeName = 'Restore on AC Power Loss';
    AttributeValue = '{value}'
  }}
  if ($res.ReturnValue -eq 0) {{ 'OK' }} else {{ "ERR:$($res.ReturnValue)" }}
}} catch {{ "ERR:$($_.Exception.Message)" }}
'''
    rc, out, err = _run_ps(ps)
    return out.startswith("OK"), out or err


def _ps_wmi_hpe_read() -> tuple[bool, str, str]:
    """HPE: HP_BIOSSettingInterface / HP_BIOSSetting."""
    ps = r'''
$ErrorActionPreference = 'Stop'
try {
  $s = Get-CimInstance -Namespace 'root/hp/InstrumentedBIOS' -ClassName HP_BIOSSetting -ErrorAction Stop |
    Where-Object { $_.Name -match 'Power-On Delay|AC Input Power|Power On' } |
    Select-Object -First 1
  if ($s) { "$($s.Name)|$($s.Value)|$($s.PossibleValues -join ',')" } else { 'NOTFOUND|' }
} catch { "ERR|$($_.Exception.Message)" }
'''
    rc, out, err = _run_ps(ps)
    if rc == 0 and "|" in out:
        parts = out.split("|", 2)
        if parts[0] == "NOTFOUND":
            return False, "", "атрибут не найден в HP_BIOSSetting"
        if parts[0] == "ERR":
            return False, "", parts[1]
        return True, parts[1] if len(parts) > 1 else "", parts[0]
    return False, "", err or "WMI HPE недоступен"


def _ps_wmi_lenovo_read() -> tuple[bool, str, str]:
    """Lenovo: Lenovo_BiosSetting."""
    ps = r'''
$ErrorActionPreference = 'Stop'
try {
  $all = Get-CimInstance -Namespace 'root/wmi' -ClassName Lenovo_BiosSetting -ErrorAction Stop
  $hit = $all | Where-Object { $_.CurrentSetting -match 'After Power Loss|Power On' } | Select-Object -First 1
  if ($hit) { "$($hit.CurrentSetting)" } else { 'NOTFOUND' }
} catch { "ERR|$($_.Exception.Message)" }
'''
    rc, out, err = _run_ps(ps)
    if rc == 0 and out:
        if out == "NOTFOUND":
            return False, "", "атрибут не найден в Lenovo_BiosSetting"
        if out.startswith("ERR|"):
            return False, "", out[4:]
        # CurrentSetting в виде "Name,Value"
        if "," in out:
            name, _, val = out.partition(",")
            return True, val.strip(), name.strip()
        return True, out, ""
    return False, "", err or "WMI Lenovo недоступен"


def _ps_wmi_lenovo_write(value: str) -> tuple[bool, str]:
    ps = f'''
$ErrorActionPreference = 'Stop'
try {{
  $all = Get-CimInstance -Namespace 'root/wmi' -ClassName Lenovo_BiosSetting -ErrorAction Stop
  $hit = $all | Where-Object {{ $_.CurrentSetting -match 'After Power Loss|Power On' }} | Select-Object -First 1
  if (-not $hit) {{ 'NOTFOUND'; exit }}
  $name = ($hit.CurrentSetting -split ',')[0]
  $r = Invoke-CimMethod -Namespace 'root/wmi' -ClassName Lenovo_SetBiosSetting -MethodName SetBiosSetting -Arguments @{{ Setting = "$name,{value}" }}
  "OK"
}} catch {{ "ERR:$($_.Exception.Message)" }}
'''
    rc, out, err = _run_ps(ps)
    return out.startswith("OK"), out or err


# --------------------------------------------------------------------------- #
#  Чтение/запись состояния
# --------------------------------------------------------------------------- #
# Включённые значения (On / Power On / Always / Restore)
_ON_VALUES = {"on", "power on", "always", "always on", "restore", "enabled", "true", "1"}
_OFF_VALUES = {"off", "power off", "last", "last state", "disabled", "false", "0"}


def _parse_onoff(value: str) -> bool | None:
    low = (value or "").strip().lower()
    if low in _ON_VALUES:
        return True
    if low in _OFF_VALUES:
        return False
    # подстроки
    if "power on" in low or "always" in low or low.startswith("on"):
        return True
    if "power off" in low or "always off" in low or low.startswith("off"):
        return False
    if "last" in low:
        return False
    return None


def read_state(vendor: Vendor) -> SettingState:
    """Читает текущее значение параметра через провайдер производителя."""
    st = SettingState()
    if vendor.family == "dell":
        ok, val, extra = _ps_wmi_dell_read()
        if ok:
            st.found = True
            st.value = val
            st.enabled = _parse_onoff(val)
            st.source = "Dell DCIM (iDRAC WMI)"
            st.can_change = True
            st.how = f"DCIM_BIOSEnumeration: {extra}"
            return st
        st.error = extra
        st.how = "Dell: WMI root\\dcim\\sysman"
    elif vendor.family == "hpe":
        ok, val, extra = _ps_wmi_hpe_read()
        if ok:
            st.found = True
            st.value = val
            st.enabled = _parse_onoff(val)
            st.source = "HPE iLO (InstrumentedBIOS WMI)"
            st.can_change = True
            st.how = f"HP_BIOSSetting: {extra}"
            return st
        st.error = extra
    elif vendor.family == "lenovo":
        ok, val, extra = _ps_wmi_lenovo_read()
        if ok:
            st.found = True
            st.value = val
            st.enabled = _parse_onoff(val)
            st.source = "Lenovo WMI (Lenovo_BiosSetting)"
            st.can_change = True
            st.how = f"{extra}: {val}"
            return st
        st.error = extra
    else:
        st.error = "Провайдер BIOS для этого производителя не поддерживается"
        st.how = "IPMI / Redfish / BIOS Setup"

    # fallback — попробуем IPMI через ipmitool, если установлен
    ok, val = _ipmi_read()
    if ok:
        st.found = True
        st.value = val
        st.enabled = _parse_onoff(val)
        st.source = "IPMI (ipmitool)"
        st.can_change = True
        st.how = "ipmitool lan print / chassis restore"
        return st
    return st


def write_state(vendor: Vendor, value: str = "On") -> tuple[bool, str]:
    """Устанавливает параметр (по умолчанию «On» = включать после потери питания)."""
    if vendor.family == "dell":
        return _ps_wmi_dell_write(value)
    if vendor.family == "lenovo":
        return _ps_wmi_lenovo_write(value)
    if vendor.family == "hpe":
        return _ps_wmi_hpe_write(value)
    # fallback: IPMI
    ok, msg = _ipmi_write(value)
    if ok:
        return True, msg
    return False, ("Автоматически изменить нельзя: нет WMI-провайдера/ipmitool "
                   "для этого сервера. Сделайте в BIOS Setup.")


def _ps_wmi_hpe_write(value: str) -> tuple[bool, str]:
    ps = f'''
$ErrorActionPreference = 'Stop'
try {{
  $s = Get-CimInstance -Namespace 'root/hp/InstrumentedBIOS' -ClassName HP_BIOSSetting -ErrorAction Stop |
    Where-Object {{ $_.Name -match 'Power-On Delay|AC Input Power|Power On' }} | Select-Object -First 1
  if (-not $s) {{ 'NOTFOUND'; exit }}
  $r = Invoke-CimMethod -Namespace 'root/hp/InstrumentedBIOS' -ClassName HP_BIOSSettingInterface -MethodName SetBIOSSetting -Arguments @{{
    Name = $s.Name; Value = '{value}'
  }}
  if ($r.ReturnValue -eq 0) {{ 'OK' }} else {{ "ERR:$($r.ReturnValue)" }}
}} catch {{ "ERR:$($_.Exception.Message)" }}
'''
    rc, out, err = _run_ps(ps)
    return out.startswith("OK"), out or err


# --------------------------------------------------------------------------- #
#  IPMI (ipmitool) — запасной путь
# --------------------------------------------------------------------------- #
def _ipmitool() -> str | None:
    import shutil
    return shutil.which("ipmitool")


def _ipmi_read() -> tuple[bool, str]:
    tool = _ipmitool()
    if not tool:
        return False, ""
    try:
        res = subprocess.run(
            [tool, "chassis", "policy", "list"],
            capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (res.stdout or "").strip()
        if res.returncode == 0 and out:
            return True, out.splitlines()[-1][:120]
    except Exception:  # noqa: BLE001
        pass
    return False, ""


def _ipmi_write(value: str) -> tuple[bool, str]:
    tool = _ipmitool()
    if not tool:
        return False, "ipmitool не установлен"
    # IPMI chassis policy: "always-on" = включать после потери питания
    policy = "always-on" if value.lower() == "on" else "previous"
    try:
        res = subprocess.run(
            [tool, "chassis", "policy", "set", policy],
            capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0, (res.stdout or res.stderr or "").strip()
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


# --------------------------------------------------------------------------- #
#  Полная диагностика + рекомендации
# --------------------------------------------------------------------------- #
def diagnose() -> Diagnosis:
    """Определяет сервер, читает параметр и формирует рекомендации."""
    admin = is_admin()
    vendor = detect_vendor()
    state = read_state(vendor)

    d = Diagnosis(vendor=vendor, state=state, admin=admin)

    # причины, если параметр не включён / не прочитан
    if not state.found:
        d.reasons.append(
            f"Текущее значение параметра прочитать не удалось: {state.error}"
        )
    elif state.enabled is False:
        d.reasons.append(
            f"Сервер настроен выключаться и не включаться самостоятельно "
            f"(текущее значение: {state.value})."
        )
    elif state.enabled is None:
        d.reasons.append(
            f"Текущее значение «{state.value}» не распознано как вкл/выкл."
        )

    # общие рекомендации + вендорские
    if state.found and state.enabled is True:
        d.recommendations.append("Параметр уже включён — сервер поднимется сам.")
    else:
        d.recommendations.extend(_vendor_recommendations(vendor, state))

    if not admin:
        d.recommendations.append(
            "Для автоматического изменения нужны права администратора: "
            "запустите утилиту правой кнопкой → «Запуск от имени администратора»."
        )
    return d


def _vendor_recommendations(v: Vendor, st: SettingState) -> list[str]:
    recs: list[str] = []
    fam = v.family
    if fam == "dell":
        recs.append(
            "Dell PowerEdge (iDRAC): в BIOS (F2 / <F2> at boot) → System Setup → "
            "System BIOS → System Security → Power Management → "
            "«AC Recovery» / «Restore on AC Power Loss» = On. "
            "Или через iDRAC (iDRAC Settings → System → Restore on AC Power Loss = On)."
        )
        recs.append(
            "Автоматически: WMI DCIM root\\dcim\\sysman → "
            "DCIM_BIOSService.SetBIOSAttributes (AttributeName='Restore on AC Power Loss', "
            "AttributeValue='On')."
        )
    elif fam == "hpe":
        recs.append(
            "HPE ProLiant (iLO): BIOS → Platform Configuration → Server Availability → "
            "«AC Input Power» / «Power-On Delay» = Power On. "
            "Или в iLO → Server Configuration → BIOS Settings."
        )
        recs.append(
            "Автоматически: WMI root\\hp\\InstrumentedBIOS → "
            "HP_BIOSSettingInterface.SetBIOSSetting «Power-On Delay»/«AC Input Power»."
        )
    elif fam == "lenovo":
        recs.append(
            "Lenovo ThinkSystem (XCC): BIOS → System Settings → Power → "
            "«After Power Loss» = Power On. "
            "Или через Lenovo XCC / OneCLI."
        )
        recs.append(
            "Автоматически: WMI root\\wmi → Lenovo_BiosSetting / Lenovo_SetBiosSetting."
        )
    elif fam == "supermicro":
        recs.append(
            "Supermicro: BIOS → Advanced → Chipset Configuration → "
            "«Restore on AC Power Loss» = Power On (или IPMI: ipmitool chassis "
            "policy set always-on)."
        )
    else:
        recs.append(
            "Обычный ПК/ноутбук: эта настройка обычно только в BIOS Setup "
            "(Del/F2 при загрузке), пункт «AC Power Recovery» / "
            "«Restore on AC Power Loss» = On."
        )
        recs.append(
            "Если это сервер другого производителя — установите ipmitool и "
            "выполните: ipmitool chassis policy set always-on "
            "(либо через Redfish API iDRAC/iLO)."
        )
    return recs
