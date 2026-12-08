from __future__ import annotations

import re


PLATFORM_PATTERNS = {
    "windows": re.compile(r"\b(windows|win32|win64|winnt)\b", re.I),
    "linux": re.compile(r"\b(linux|ubuntu|debian|red\s+hat|rhel|centos|fedora)\b", re.I),
    "android": re.compile(r"\bandroid\b", re.I),
    "ios": re.compile(r"\b(ios|iphone|ipad|ipod)\b", re.I),
    "macos": re.compile(r"\b(mac\s?os(?:\s?x)?|macos|os\s?x|darwin)\b", re.I),
    "bsd": re.compile(r"\b(freebsd|openbsd|netbsd|dragonfly\s?bsd)\b", re.I),
    "solaris": re.compile(r"\b(solaris|sunos)\b", re.I),
    "aix": re.compile(r"\baix\b", re.I),
    "chromeos": re.compile(r"\b(chrome\s?os|chromebook)\b", re.I),
}

VENDOR_PATTERNS = {
    "Microsoft": re.compile(r"\bmicrosoft\b", re.I),
    "Cisco": re.compile(r"\bcisco\b", re.I),
    "Oracle": re.compile(r"\boracle\b", re.I),
    "Adobe": re.compile(r"\badobe\b", re.I),
    "Apple": re.compile(r"\bapple\b", re.I),
    "Intel": re.compile(r"\bintel\b", re.I),
    "Google": re.compile(r"\bgoogle\b", re.I),
    "IBM": re.compile(r"\bibm\b", re.I),
    "Apache": re.compile(r"\bapache\b", re.I),
    "Mozilla": re.compile(r"\bmozilla\b", re.I),
    "VMware": re.compile(r"\bvmware\b", re.I),
    "Samsung": re.compile(r"\bsamsung\b", re.I),
    "D-Link": re.compile(r"\bd[ -]?link\b", re.I),
    "TP-Link": re.compile(r"\btp[ -]?link\b", re.I),
    "Netgear": re.compile(r"\bnetgear\b", re.I),
    "Fortinet": re.compile(r"\bfortinet\b", re.I),
    "Juniper": re.compile(r"\bjuniper\b", re.I),
    "NVIDIA": re.compile(r"\bnvidia\b", re.I),
    "Red Hat": re.compile(r"\b(red\s?hat|rhel)\b", re.I),
    "Canonical": re.compile(r"\bcanonical\b", re.I),
    "Toshiba": re.compile(r"\btoshiba\b", re.I),
    "Dell": re.compile(r"\bdell\b", re.I),
    "HP": re.compile(r"\b(hewlett[ -]packard|hp)\b", re.I),
    "Lenovo": re.compile(r"\blenovo\b", re.I),
    "SAP": re.compile(r"\bsap\b", re.I),
    "MySQL": re.compile(r"\bmysql\b", re.I),
    "OpenSSL": re.compile(r"\bopenssl\b", re.I),
    "WordPress": re.compile(r"\bwordpress\b", re.I),
}

VULNERABILITY_PATTERNS = {
    "sql_injection": re.compile(r"sql injection|inyecci[oó]n de sql", re.I),
    "cross_site_scripting": re.compile(r"cross.site scripting|secuencias? de comandos en sitios? cruzados?|\bxss\b", re.I),
    "buffer_overflow": re.compile(r"buffer overflow|desbordamiento de b[uú]fer", re.I),
    "command_injection": re.compile(r"command injection|inyecci[oó]n de comandos", re.I),
    "denial_of_service": re.compile(r"denial of service|denegaci[oó]n de servicio", re.I),
    "privilege_escalation": re.compile(r"privilege escalation|elevaci[oó]n de privilegios", re.I),
    "information_disclosure": re.compile(r"information disclosure|divulgaci[oó]n de informaci[oó]n", re.I),
    "remote_code_execution": re.compile(r"remote code execution|arbitrary code execution|ejecuci[oó]n remota de c[oó]digo|ejecutar c[oó]digo arbitrario", re.I),
    "csrf": re.compile(r"cross.site request forgery|\bcsrf\b|falsificaci[oó]n de peticiones? en sitios? cruzados?", re.I),
    "path_traversal": re.compile(r"path traversal|directory traversal|traversal de directorios?|recorrido de rutas?", re.I),
    "memory_corruption": re.compile(r"memory corruption|corrupci[oó]n de memoria|use.after.free|uso.despu[eé]s de liberar", re.I),
    "authentication_bypass": re.compile(r"authentication bypass|bypass de autenticaci[oó]n|elusi[oó]n de autenticaci[oó]n", re.I),
}


def derive_metadata(translation_title: str | None, content: str) -> dict:
    system_label = (translation_title or "").strip() or None
    # Keep system/vendor extraction limited to INCIBE's affected-system title,
    # so incidental mentions in the narrative do not become false metadata.
    source_text = system_label or ""
    platforms = sorted(name for name, pattern in PLATFORM_PATTERNS.items() if pattern.search(source_text))
    vendors = sorted(name for name, pattern in VENDOR_PATTERNS.items() if pattern.search(source_text))
    vuln_types = sorted(name for name, pattern in VULNERABILITY_PATTERNS.items() if pattern.search(content))
    return {
        "affected_system_label": system_label,
        "affected_platforms": platforms,
        "affected_vendors": vendors,
        "vulnerability_types": vuln_types,
    }
