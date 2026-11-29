#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "Dockerfile"
OUTPUT = ROOT / "infisical-aio.xml"
CHANGELOG = ROOT / "CHANGELOG.md"


def docker_arg(name: str) -> str:
    pattern = re.compile(rf"^ARG {re.escape(name)}=(.+)$", re.MULTILINE)
    match = pattern.search(DOCKERFILE.read_text())
    if not match:
        raise SystemExit(f"Missing Dockerfile ARG {name}")
    return match.group(1).strip()


ENV_SCHEMA_PATH = "backend/src/lib/config/env.ts"
# The settings an instance admin can also change in the admin console. They left
# envSchema for this module, so the template has to read both.
ENV_OVERRIDES_PATH = (
    "backend/src/domains/platform/instance-config-core/ce/models/env-overrides.ts"
)


def fetch_env_source(version: str, path: str = ENV_SCHEMA_PATH) -> str:
    url = f"https://raw.githubusercontent.com/Infisical/infisical/{version}/{path}"
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "raw.githubusercontent.com":
        raise SystemExit(f"Refusing to fetch env schema from unexpected URL: {url}")
    try:
        with urlopen(
            url, timeout=30
        ) as response:  # nosec B310 - scheme and host are validated immediately above
            return response.read().decode("utf-8")
    except (HTTPError, URLError) as exc:
        raise SystemExit(
            f"Unable to fetch upstream env schema from {url}: {exc}"
        ) from exc


def _object_keys(block: str) -> list[str]:
    keys: list[str] = []
    for line in block.splitlines():
        match = re.match(r"\s*([A-Z0-9_]+):", line)
        if match:
            keys.append(match.group(1))
    return keys


def _named_object_block(source: str, name: str) -> str:
    start = source.index(f"const {name} = z.object({{")
    return source[start : source.index("\n});", start)]


def parse_schema_keys(source: str) -> list[str]:
    """Keys of envSchema, including schemas it spreads in with `...name.shape`."""
    start = source.index("const envSchema = z")
    end = source.index(".refine(", start)
    keys: list[str] = []
    for line in source[start:end].splitlines():
        spread = re.match(r"\s*\.\.\.(\w+)\.shape,", line)
        if spread:
            keys.extend(_object_keys(_named_object_block(source, spread.group(1))))
            continue
        match = re.match(r"\s*([A-Z0-9_]+):", line)
        if match:
            keys.append(match.group(1))
    return keys


def parse_override_fields(source: str) -> dict[str, str]:
    """The admin console's overridable settings and their upstream descriptions."""
    start = source.index("const OVERRIDE_GROUPS = {")
    end = re.compile(r"^}", re.MULTILINE).search(source, start + 1)
    if end is None:
        raise SystemExit("OVERRIDE_GROUPS has no closing brace")
    block = source[start : end.start()]
    fields: dict[str, str] = {}
    pattern = r'key: "([A-Z0-9_]+)",\s*description:\s*"((?:[^"\\]|\\.)*)"'
    for key, description in re.findall(pattern, block):
        fields[key] = description.replace('\\"', '"')
    return fields


SKIP_KEYS = {
    "HOST",
    "PORT",
    "NODE_ENV",
    "INFISICAL_PLATFORM_VERSION",
    "BCRYPT_SALT_ROUND",
    # Deprecated alias of DISABLE_POSTGRES_AUDIT_LOG_STORAGE.
    "DISABLE_AUDIT_LOG_STORAGE",
}
MASK_HINTS = ("PASSWORD", "SECRET", "TOKEN", "KEY", "CERT", "DSN")
BOOL_DEFAULTS = {
    "TELEMETRY_ENABLED": "false|true",  # nosec B105
    "QUEUE_WORKERS_ENABLED": "true|false",  # nosec B105
    "DISABLE_SECRET_SCANNING": "false|true",  # nosec B105
    "CLICKHOUSE_AUDIT_LOG_ENABLED": "true|false",  # nosec B105
    "AUDIT_LOG_STREAMS_ENABLED": "true|false",  # nosec B105
    "DISABLE_POSTGRES_AUDIT_LOG_STORAGE": "false|true",  # nosec B105
    "KUBERNETES_AUTO_FETCH_SERVICE_ACCOUNT_TOKEN": "false|true",  # nosec B105
    "SMTP_IGNORE_TLS": "false|true",  # nosec B105
    "SMTP_REQUIRE_TLS": "true|false",  # nosec B105
    "SMTP_TLS_REJECT_UNAUTHORIZED": "true|false",  # nosec B105
    "OTEL_TELEMETRY_COLLECTION_ENABLED": "false|true",  # nosec B105
    "SHOULD_USE_DATADOG_TRACER": "false|true",  # nosec B105
    "DATADOG_PROFILING_ENABLED": "false|true",  # nosec B105
    "ALLOW_INTERNAL_IP_CONNECTIONS": "false|true",  # nosec B105
    "USE_PG_QUEUE": "false|true",  # nosec B105
    "SHOULD_INIT_PG_QUEUE": "false|true",  # nosec B105
    "DYNAMIC_SECRET_ALLOW_INTERNAL_IP": "false|true",  # nosec B105
    "ENABLE_MSSQL_SECRET_ROTATION_ENCRYPT": "true|false",  # nosec B105
    "MAINTENANCE_MODE": "false|true",  # nosec B105
    "DISABLE_PUBLIC_SECRET_SHARING": "false|true",  # nosec B105
}
MANUAL_KEYS = {
    "SITE_URL",
    "ENCRYPTION_KEY",
    "AUTH_SECRET",
    "DB_CONNECTION_URI",
    "REDIS_URL",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM_ADDRESS",
    "SMTP_FROM_NAME",
    "TELEMETRY_ENABLED",
    "INITIAL_ORGANIZATION_NAME",
}


def config_name(key: str) -> str:
    if key.startswith("SMTP_"):
        return f"[SMTP] {key}"
    if key.startswith("CLIENT_") or key.startswith("DEFAULT_SAML_"):
        return f"[SSO/Auth] {key}"
    if key.startswith("INF_APP_CONNECTION_"):
        return f"[App Connections] {key}"
    if key.startswith("SECRET_SCANNING_") or key.startswith("DISABLE_SECRET_SCANNING"):
        return f"[Secret Scanning] {key}"
    if (
        key.startswith("OTEL_")
        or key.startswith("DATADOG_")
        or key.startswith("POSTHOG_")
        or key.startswith("TELEMETRY_")
    ):
        return f"[Telemetry] {key}"
    if (
        key.startswith("CLICKHOUSE_")
        or key.startswith("AUDIT_")
        or key.startswith("DISABLE_POSTGRES_AUDIT_LOG_STORAGE")
    ):
        return f"[Audit Logs] {key}"
    if key.startswith("REDIS_"):
        return f"[Redis] {key}"
    if (
        key.startswith("DB_")
        or key.startswith("SANITIZED_SCHEMA")
        or key.startswith("GENERATE_SANITIZED_SCHEMA")
    ):
        return f"[Database] {key}"
    if key.startswith("OBJECT_STORAGE_"):
        return f"[Object Storage] {key}"
    if key == "DISABLE_PUBLIC_SECRET_SHARING":
        return f"[Network/Security] {key}"
    if key.startswith("ACME_"):
        return f"[ACME] {key}"
    if key.startswith("GATEWAY_") or key.startswith("RELAY_") or key.startswith("PAM_"):
        return f"[Gateway/PAM] {key}"
    if key.startswith("HSM_"):
        return f"[HSM] {key}"
    if key.startswith("CORS_") or key.endswith("_HEADER_KEY"):
        return f"[Network/Security] {key}"
    if (
        key.startswith("LICENSE_")
        or key.startswith("INFISICAL_")
        or key in {"INFISICAL_CLOUD", "INFISICAL_DEDICATED"}
    ):
        return f"[Platform] {key}"
    return f"[Advanced] {key}"


# Settings upstream reads straight from process.env, outside any schema.
EXTRA_KEYS = ("OTEL_SEMCONV_STABILITY_OPT_IN",)

OVERRIDE_NOTE = " Also settable in the admin console, which overrides this value."


def description_for(key: str, overrides: dict[str, str] | None = None) -> str:
    if overrides and key in overrides:
        return overrides[key] + OVERRIDE_NOTE
    custom = {
        "OBJECT_STORAGE_S3_BUCKET": "General purpose S3 bucket for Agent Vault session logs (default storage). Requires the region; setting only part of the bucket settings stops Infisical from starting.",
        "OBJECT_STORAGE_S3_REGION": "AWS region of that bucket, such as us-east-1. Requires the bucket.",
        "OBJECT_STORAGE_S3_PREFIX": "Folder in the bucket to store files under, such as infisical; no slash at the start or end.",
        "OBJECT_STORAGE_S3_ACCESS_KEY_ID": "Access key ID of an IAM user that can use the bucket, set together with the secret. Blank uses the AWS SDK's default credential chain.",
        "OBJECT_STORAGE_S3_SECRET_ACCESS_KEY": "Secret access key for that access key ID.",
        "SECRET_SCANNING_SCAN_TIMEOUT": "How long one scan may run before it is cancelled and marked failed, as a duration such as 90s, 10m or 2h (upstream default 10m).",
        "OTEL_SEMCONV_STABILITY_OPT_IN": "Which OpenTelemetry semantic conventions the HTTP metrics follow. Blank applies http, the stable names; http/dup also emits the old names while dashboards move, roughly doubling those metrics.",
        "SECRET_SCANNING_CLONE_TIMEOUT": "How long cloning a repository may take before the scan is cancelled and marked failed, as a duration (upstream default 10m).",
        "SITE_URL": "Canonical public URL for your instance, including http or https. This should match the real URL users and reverse proxies will use.",
        "ENCRYPTION_KEY": "Optional manual override for the platform encryption key. Leave blank to let the wrapper generate and persist it automatically.",
        "AUTH_SECRET": "Optional manual override for the JWT auth secret. Leave blank to let the wrapper generate and persist it automatically.",  # nosec B105
        "DB_CONNECTION_URI": "Leave blank for the bundled PostgreSQL database. Set this to use an external Postgres instance instead.",
        "REDIS_URL": "Leave blank for the bundled Redis instance. Set this to use an external Redis instance instead.",
        "SMTP_HOST": "Optional external SMTP server hostname for transactional email features. Leave blank to use the bundled local Mailpit inbox for local or lab mail capture.",
        "SMTP_PORT": "External SMTP server port. If SMTP_HOST is blank, the wrapper uses bundled Mailpit on internal port 1025 instead.",
        "SMTP_USERNAME": "Optional external SMTP username.",
        "SMTP_PASSWORD": "Optional external SMTP password.",  # nosec B105
        "SMTP_FROM_ADDRESS": "Optional sender email address used for Infisical emails. When bundled Mailpit is active and this is blank, the wrapper defaults it to no-reply@infisical.local.",
        "SMTP_FROM_NAME": "Optional sender display name. Default is Infisical.",
        "TELEMETRY_ENABLED": "Usage telemetry toggle. The AIO wrapper defaults this to false for privacy-first self-hosting.",
        "INITIAL_ORGANIZATION_NAME": "Optional default organization name shown during initial signup when you are not using API bootstrap.",
    }
    return custom.get(key, f"Advanced upstream Infisical environment variable `{key}`.")


def render_config(key: str, overrides: dict[str, str] | None = None) -> str:
    default = BOOL_DEFAULTS.get(key, "")
    value = default.split("|", 1)[0] if "|" in default else default
    mask = "true" if any(part in key for part in MASK_HINTS) else "false"
    description = html.escape(description_for(key, overrides), quote=True)
    return (
        f'  <Config Name="{html.escape(config_name(key), quote=True)}" '
        f'Target="{html.escape(key, quote=True)}" Default="{html.escape(default, quote=True)}" '
        f'Mode="" Description="{description}" Type="Variable" Display="advanced" Required="false" Mask="{mask}">'
        f"{html.escape(value)}</Config>"
    )


def fallback_changes() -> str:
    body = (
        "### 2026-04-20\n"
        "- Generated from CHANGELOG.md during release preparation. Do not edit manually.\n"
        "- Initial public release has not been cut yet.\n"
        "- The source repo is validating the bundled PostgreSQL 16 + Redis 7 wrapper, "
        "local Mailpit inbox integration, first-run secret persistence, and the generated "
        "Infisical config surface."
    )
    return html.escape(body, quote=False).replace("\n", "&#xD;\n")


def latest_changelog_version(changelog: Path) -> str | None:
    pattern = re.compile(r"^##\s+(?:\[([^\]]+)\]\([^)]+\)|([^\s]+))")
    for line in changelog.read_text().splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        version = match.group(1) or match.group(2)
        if version != "Unreleased":
            return version
    return None


def extract_release_notes(version: str, changelog: Path) -> str:
    heading = re.compile(
        rf"^##\s+(?:\[{re.escape(version)}\]\([^)]+\)|{re.escape(version)})(?:\s+-\s+.+)?$"
    )
    next_heading = re.compile(r"^##\s+")
    lines = changelog.read_text().splitlines()
    start = None
    for idx, line in enumerate(lines):
        if heading.match(line.strip()):
            start = idx + 1
            break
    if start is None:
        raise ValueError(f"Unable to find release section for {version} in {changelog}")
    end = len(lines)
    for idx in range(start, len(lines)):
        if next_heading.match(lines[idx].strip()):
            end = idx
            break
    notes = "\n".join(lines[start:end]).strip()
    if not notes:
        raise ValueError(f"Release section for {version} in {changelog} is empty")
    return notes


def release_heading(version: str, changelog: Path) -> str:
    heading = re.compile(
        rf"^##\s+(?:\[{re.escape(version)}\]\([^)]+\)|{re.escape(version)})(?:\s+-\s+(.+))?$"
    )
    for line in changelog.read_text().splitlines():
        match = heading.match(line.strip())
        if match:
            release_date = (match.group(1) or "").strip()
            if release_date:
                return f"### {release_date}"
            break
    return f"### {version}"


def render_changes() -> str:
    if not CHANGELOG.exists():
        return fallback_changes()
    version = latest_changelog_version(CHANGELOG)
    if not version:
        return fallback_changes()
    try:
        notes = extract_release_notes(version, CHANGELOG)
    except ValueError:
        return fallback_changes()

    lines: list[str] = [
        release_heading(version, CHANGELOG),
        "- Generated from CHANGELOG.md during release preparation. Do not edit manually.",
    ]
    for line in notes.splitlines():
        stripped = line.rstrip()
        if not stripped:
            continue
        if stripped.startswith("<!--") and stripped.endswith("-->"):
            continue
        if re.match(r"^\[[^\]]+\]:\s+https?://", stripped):
            continue
        if stripped.startswith("Full Changelog:"):
            continue
        if stripped.startswith("## "):
            continue
        if stripped.startswith("### "):
            continue
        if stripped.startswith("- "):
            lines.append(stripped)
            continue
        lines.append(f"- {stripped.lstrip('- ').strip()}")
    return html.escape("\n".join(lines).strip(), quote=False).replace("\n", "&#xD;\n")


def render_xml() -> str:
    version = docker_arg("UPSTREAM_VERSION")
    env_source = fetch_env_source(version)
    overrides = parse_override_fields(fetch_env_source(version, ENV_OVERRIDES_PATH))
    keys: list[str] = []
    for key in [*parse_schema_keys(env_source), *EXTRA_KEYS, *overrides]:
        if key not in SKIP_KEYS and key not in MANUAL_KEYS and key not in keys:
            keys.append(key)
    configs = "\n".join(render_config(key, overrides) for key in keys)
    changes = render_changes()
    return f"""<?xml version="1.0"?>
<Container version="2">
  <Name>infisical-aio</Name>
  <Repository>jsonbored/infisical-aio:latest</Repository>
  <Registry>https://hub.docker.com/r/jsonbored/infisical-aio</Registry>
  <Network>bridge</Network>
  <MyIP/>
  <Shell>sh</Shell>
  <Privileged>false</Privileged>
  <Support>https://github.com/JSONbored/infisical-aio/issues</Support>
  <Project>https://github.com/JSONbored/infisical-aio</Project>
  <Overview>Infisical is an open-source secrets management platform for teams, infrastructure, and application credentials.&#xD;
&#xD;
[b]All-In-One Unraid Edition[/b]&#xD;
`infisical-aio` wraps the official Infisical container and bundles the required PostgreSQL and Redis services into one Unraid-first install path. It also includes a bundled Mailpit inbox so default startup and local email-dependent flows work without forcing a real SMTP relay on day one. That keeps the beginner setup small while still exposing the wider upstream configuration surface in Advanced View.&#xD;
&#xD;
[b]Quick Install (Beginners)[/b]&#xD;
1. Install the template and keep the default `/config` and `/data` paths unless you have a reason to move them.&#xD;
2. Set [code]SITE_URL[/code] to the real URL users will visit, such as [code]https://secrets.example.com[/code] or [code]http://tower.local:8080[/code].&#xD;
3. Start the container. The wrapper will auto-generate and persist [code]ENCRYPTION_KEY[/code] and [code]AUTH_SECRET[/code] if you leave them blank, and bundled Mailpit inbox UI credentials will be stored in [code]/config/aio/generated.env[/code]. Publish [code]Local Mail Inbox Port[/code] only when you intentionally need host-network inbox access.&#xD;
4. Either create the first account in the UI, or fill the optional [code]AIO_BOOTSTRAP_*[/code] fields in Advanced View to bootstrap the first admin and organization automatically.&#xD;
&#xD;
[b]Power Users (Advanced View)[/b]&#xD;
- Advanced View exposes the broader Infisical self-hosting environment surface, including SMTP, SSO, audit logging, telemetry, secret scanning, app connections, gateway/PAM controls, and expert network/security knobs.&#xD;
- Leave [code]DB_CONNECTION_URI[/code] and [code]REDIS_URL[/code] blank for the easiest bundled path. Set them only if you want to use external PostgreSQL or Redis instead of the embedded services.&#xD;
- Leave [code]SMTP_HOST[/code] blank for the bundled local Mailpit inbox, or point it at a real external SMTP server if you do not want the bundled inbox.&#xD;
- If you enable Prometheus metrics export, publish the optional [code]9464[/code] metrics port in Advanced View so your scraper can reach it.&#xD;
&#xD;
[b]Important Notes[/b]&#xD;
- The default AIO path embeds PostgreSQL and Redis for convenience. That is simpler for first boot, but it is not the same as a highly available production deployment.&#xD;
- Infisical itself recommends external high-availability PostgreSQL and Redis for more serious production deployments.&#xD;
- The bundled Mailpit inbox is for local or lab use. It is not a production mail relay and should not be confused with real deliverability infrastructure.&#xD;
- [code]SITE_URL[/code] matters. If you set it wrong, browser flows, links, email behavior, and some integrations will break in subtle ways.&#xD;
- If you enable automatic bootstrap, you are creating a highly privileged instance-admin identity during first boot. Treat those credentials carefully.</Overview>
  <Changes>{changes}</Changes>
  <Category>Security Tools:Utilities</Category>
  <WebUI>http://[IP]:[PORT:8080]</WebUI>
  <TemplateURL>https://raw.githubusercontent.com/JSONbored/awesome-unraid/main/infisical-aio.xml</TemplateURL>
  <ReadMe>https://github.com/JSONbored/infisical-aio#readme</ReadMe>
  <Icon>https://raw.githubusercontent.com/JSONbored/awesome-unraid/main/icons/infisical.png</Icon>
  <ExtraSearchTerms>secrets manager vault devops credentials certificates pki pam secret scanning self-hosted</ExtraSearchTerms>
  <Requires>Use a correct public or LAN [code]SITE_URL[/code] and back up both your PostgreSQL data and the persisted [code]ENCRYPTION_KEY[/code]. For larger or higher-availability deployments, move PostgreSQL and Redis out of the bundled container and use the advanced external override fields.</Requires>
  <Screenshot>https://raw.githubusercontent.com/JSONbored/awesome-unraid/main/screenshots/infisical-aio/01-login.png</Screenshot>
  <Screenshot>https://raw.githubusercontent.com/JSONbored/awesome-unraid/main/screenshots/infisical-aio/02-dashboard.png</Screenshot>
  <Screenshot>https://raw.githubusercontent.com/JSONbored/awesome-unraid/main/screenshots/infisical-aio/03-project.png</Screenshot>
  <ExtraParams/>
  <PostArgs/>
  <CPUset/>
  <DateInstalled/>
  <DonateText>Support JSONbored on GitHub Sponsors.</DonateText>
  <DonateLink>https://github.com/sponsors/JSONbored</DonateLink>
  <Description/>
  <Networking>
    <Mode>bridge</Mode>
    <Publish>
      <Port>
        <HostPort>8080</HostPort>
        <ContainerPort>8080</ContainerPort>
        <Protocol>tcp</Protocol>
      </Port>
      <Port>
        <HostPort></HostPort>
        <ContainerPort>8025</ContainerPort>
        <Protocol>tcp</Protocol>
      </Port>
    </Publish>
  </Networking>
  <Data>
    <Volume>
      <HostDir>/mnt/user/appdata/infisical-aio/config</HostDir>
      <ContainerDir>/config</ContainerDir>
      <Mode>rw</Mode>
    </Volume>
    <Volume>
      <HostDir>/mnt/user/appdata/infisical-aio/data</HostDir>
      <ContainerDir>/data</ContainerDir>
      <Mode>rw</Mode>
    </Volume>
  </Data>
  <Environment/>

  <Config Name="Web UI Port" Target="8080" Default="8080" Mode="tcp" Description="Main Infisical web and API port." Type="Port" Display="always" Required="true" Mask="false">8080</Config>
  <Config Name="Local Mail Inbox Port" Target="8025" Default="" Mode="tcp" Description="Optional host port for the bundled Mailpit inbox UI used in local or lab email capture. Leave blank unless you intentionally need inbox UI access from the host network." Type="Port" Display="advanced" Required="false" Mask="false"></Config>
  <Config Name="Prometheus Metrics Port" Target="9464" Default="" Mode="tcp" Description="Optional host port for OTEL Prometheus metrics. Leave blank unless you enable OTEL_TELEMETRY_COLLECTION_ENABLED=true and OTEL_EXPORT_TYPE=prometheus." Type="Port" Display="advanced" Required="false" Mask="false"></Config>
  <Config Name="AppData - Config" Target="/config" Default="/mnt/user/appdata/infisical-aio/config" Mode="rw" Description="Persistent wrapper state, generated first-run secrets, and optional bootstrap artifacts." Type="Path" Display="always" Required="true" Mask="false">/mnt/user/appdata/infisical-aio/config</Config>
  <Config Name="AppData - Data" Target="/data" Default="/mnt/user/appdata/infisical-aio/data" Mode="rw" Description="Persistent bundled PostgreSQL and Redis data for the default AIO path." Type="Path" Display="always" Required="true" Mask="false">/mnt/user/appdata/infisical-aio/data</Config>
  <Config Name="Site URL" Target="SITE_URL" Default="http://tower.local:8080" Mode="" Description="Canonical public URL for your instance, including http or https. This should match the real URL users and reverse proxies will use." Type="Variable" Display="always" Required="true" Mask="false">http://tower.local:8080</Config>

  <Config Name="Encryption Key" Target="ENCRYPTION_KEY" Default="" Mode="" Description="Optional manual override for the platform encryption key. Leave blank to let the wrapper generate and persist it automatically." Type="Variable" Display="advanced" Required="false" Mask="true"/>
  <Config Name="Auth Secret" Target="AUTH_SECRET" Default="" Mode="" Description="Optional manual override for the JWT auth secret. Leave blank to let the wrapper generate and persist it automatically." Type="Variable" Display="advanced" Required="false" Mask="true"/>
  <Config Name="Initial Organization Name" Target="INITIAL_ORGANIZATION_NAME" Default="" Mode="" Description="Optional default organization name shown during initial signup when you are not using API bootstrap." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="External PostgreSQL DB_CONNECTION_URI" Target="DB_CONNECTION_URI" Default="" Mode="" Description="Leave blank for the bundled PostgreSQL database. Set this to use an external Postgres instance instead." Type="Variable" Display="advanced" Required="false" Mask="true"/>
  <Config Name="External Redis REDIS_URL" Target="REDIS_URL" Default="" Mode="" Description="Leave blank for the bundled Redis instance. Set this to use an external Redis instance instead." Type="Variable" Display="advanced" Required="false" Mask="true"/>
  <Config Name="[Network/Security] NODE_EXTRA_CA_CERTS" Target="NODE_EXTRA_CA_CERTS" Default="" Mode="" Description="Optional path to a PEM CA bundle inside the container for private or self-signed upstream certificates, such as external Redis over rediss://. Because /config is persistent, a typical path is /config/aio/certs/custom-ca.pem." Type="Variable" Display="advanced" Required="false" Mask="false"/>

  <Config Name="Auto Bootstrap Admin Email" Target="AIO_BOOTSTRAP_EMAIL" Default="" Mode="" Description="Optional first admin email for automatic instance bootstrap. Leave blank to bootstrap manually in the UI." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="Auto Bootstrap Admin Password" Target="AIO_BOOTSTRAP_PASSWORD" Default="" Mode="" Description="Optional first admin password for automatic instance bootstrap." Type="Variable" Display="advanced" Required="false" Mask="true"/>
  <Config Name="Auto Bootstrap Organization" Target="AIO_BOOTSTRAP_ORGANIZATION" Default="" Mode="" Description="Optional organization name used by the automatic bootstrap flow." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="Auto Bootstrap Save Response" Target="AIO_BOOTSTRAP_SAVE_RESPONSE" Default="false|true" Mode="" Description="When true, the bootstrap API response is persisted to /config/aio/bootstrap-response.json. Treat that file like a root credential." Type="Variable" Display="advanced" Required="false" Mask="false">false</Config>

  <Config Name="Bundled Local Mail Inbox" Target="AIO_ENABLE_BUNDLED_MAILPIT" Default="true|false" Mode="" Description="When true and SMTP_HOST is left blank, the wrapper runs a bundled Mailpit inbox so Infisical can send local or lab mail without requiring a real SMTP relay. Set false only if you intentionally want SMTP to stay unset until you configure an external server." Type="Variable" Display="advanced" Required="false" Mask="false">true</Config>
  <Config Name="Bundled Local Mail UI Username" Target="AIO_MAILPIT_UI_USERNAME" Default="" Mode="" Description="Optional manual username for the bundled Mailpit inbox UI. Leave blank to let the wrapper generate and persist one in /config/aio/generated.env." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="Bundled Local Mail UI Password" Target="AIO_MAILPIT_UI_PASSWORD" Default="" Mode="" Description="Optional manual password for the bundled Mailpit inbox UI. Leave blank to let the wrapper generate and persist one in /config/aio/generated.env." Type="Variable" Display="advanced" Required="false" Mask="true"/>

  <Config Name="[SMTP] SMTP_HOST" Target="SMTP_HOST" Default="" Mode="" Description="Optional external SMTP server hostname for transactional email features. Leave blank to use the bundled local Mailpit inbox for local or lab mail capture." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="[SMTP] SMTP_PORT" Target="SMTP_PORT" Default="" Mode="" Description="External SMTP server port. If SMTP_HOST is blank, the wrapper uses bundled Mailpit on internal port 1025 instead." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="[SMTP] SMTP_USERNAME" Target="SMTP_USERNAME" Default="" Mode="" Description="Optional external SMTP username." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="[SMTP] SMTP_PASSWORD" Target="SMTP_PASSWORD" Default="" Mode="" Description="Optional external SMTP password." Type="Variable" Display="advanced" Required="false" Mask="true"/>
  <Config Name="[SMTP] SMTP_FROM_ADDRESS" Target="SMTP_FROM_ADDRESS" Default="" Mode="" Description="Optional sender email address used for Infisical emails. When bundled Mailpit is active and this is blank, the wrapper defaults it to no-reply@infisical.local." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="[SMTP] SMTP_FROM_NAME" Target="SMTP_FROM_NAME" Default="" Mode="" Description="Optional sender display name. Default is Infisical." Type="Variable" Display="advanced" Required="false" Mask="false"/>
  <Config Name="[Telemetry] TELEMETRY_ENABLED" Target="TELEMETRY_ENABLED" Default="false|true" Mode="" Description="Usage telemetry toggle. The AIO wrapper defaults this to false for privacy-first self-hosting." Type="Variable" Display="advanced" Required="false" Mask="false">false</Config>

{configs}
</Container>
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate the canonical infisical-aio Community Apps template."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT,
        help="Where to write the generated XML.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if the generated XML does not match the current output file.",
    )
    args = parser.parse_args()

    rendered = render_xml()
    output_path = args.output
    if args.check:
        existing = output_path.read_text() if output_path.exists() else ""
        if existing != rendered:
            print(
                f"{output_path} is out of date with the generated template. "
                "Run scripts/generate_infisical_template.py to refresh it.",
                file=sys.stderr,
            )
            return 1
        print(f"{output_path} matches the generated template")
        return 0

    output_path.write_text(rendered)
    print(f"Wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
