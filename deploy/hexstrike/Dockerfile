# The HexStrike execution-backend image (Spec 006).
#
# WHAT THIS IS. Upstream HexStrike AI (github.com/0x4m4/hexstrike-ai) is NOT a bundle of
# tools and ships NO official image — it is a Flask server (`hexstrike_server.py`, port
# 8888) that shells out to security tools that must already be present on the host. So the
# backend our worker talks to is: that server, plus the specific tools our profiles can
# dispatch, baked into one image. This file builds exactly that.
#
# WHAT IT IS NOT. It does not install the full 150-tool catalogue. It installs only the
# tools `backend/src/services/scans/backends/hexstrike/profiles.py` can ever route to —
# every outgoing path is allow-listed there, so anything not listed can never be dispatched
# and has no reason to be in the image. Keeping the image to that set keeps it auditable and
# far smaller than a whole-Kali build.
#
# TOOLS INSTALLED (and the profile that uses them):
#   recon : subfinder, dnsx, httpx, naabu                 (ProjectDiscovery)
#   web   : + katana, nuclei                              (ProjectDiscovery)
#   exploit: + metasploit-framework (msfconsole/msfvenom), pwntools, angr
# The intelligence endpoint (/api/intelligence/select-tools) and payload generation
# (/api/payloads/generate, via msfvenom) are served by hexstrike_server.py itself.
#
# NOT BUILD-VERIFIED HERE. This was authored in a container without Docker and a multi-GB
# Kali/Metasploit build cannot run there. It is a reviewed starting point to build on a
# Docker host (see BUILD.md). Pin HEXSTRIKE_REF to a reviewed commit before any real build.

FROM kalilinux/kali-rolling

# A reviewed upstream commit or tag. Do NOT ship `main`: pin it so a build is reproducible
# and so upstream cannot change what runs under us between builds.
ARG HEXSTRIKE_REF=main

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1

# The tool set our profiles allow-list, nothing more. ProjectDiscovery's httpx is the
# `httpx-toolkit` package (the bare name is the unrelated Python HTTP client).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      git ca-certificates curl python3 python3-pip python3-venv \
      subfinder dnsx naabu katana nuclei httpx-toolkit \
      metasploit-framework nmap \
 && rm -rf /var/lib/apt/lists/*

# The two heavier exploit-profile tools are Python packages, not apt tools.
RUN pip3 install --no-cache-dir pwntools angr

# Upstream server. Pinned, then its Python deps.
WORKDIR /opt
RUN git clone https://github.com/0x4m4/hexstrike-ai.git hexstrike \
 && cd hexstrike \
 && git checkout "${HEXSTRIKE_REF}" \
 && pip3 install --no-cache-dir -r requirements.txt

# Run unprivileged, matching the compose overlay (user 10001, caps dropped). Note: with
# CAP_NET_RAW dropped, naabu/nmap fall back to TCP connect scans rather than SYN — a
# deliberate trade for not running the tool host as root. See BUILD.md.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin hexstrike
USER 10001:10001
WORKDIR /opt/hexstrike

EXPOSE 8888
HEALTHCHECK --interval=15s --timeout=5s --retries=5 --start-period=20s \
  CMD curl -fsS http://localhost:8888/health || exit 1

CMD ["python3", "hexstrike_server.py", "--port", "8888"]
