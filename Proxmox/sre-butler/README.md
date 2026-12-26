# 🥭 Autonomous SRE Butler & Adaptive Threat Intelligence Engine

> **Zero-Root, Event-Driven In-Situ SRE Daemon and Adaptive CTI Defense for Proxmox Homelabs.**

---

## ⚠️ Status: Reference Design, Not a Running Service

| Part | In this folder |
|---|---|
| SBOM matching, signed single-use approval with expiry | Implemented and self-tested |
| CTI feed polling, log forensics, CrowdSec bans, pull requests, Telegram delivery, health loops | Design only |

**Lesson from operation:** earlier versions returned `APPLIED_SUCCESS` after an approval although nothing was executed, and reported `0` past matches although no log search ran. The private counterpart was retired for that reason. An approval now returns `APPROVED_NOT_EXECUTED` until you supply an executor that checks its own effect.

---

## 📌 Architecture Overview

The **Autonomous SRE Butler** pattern transforms reactive homelab maintenance into an intelligent, closed-loop resilience system:

1. **Dual-Loop Health Monitoring**:
   * **Fast Loop (60s)**: Probes internal compute health and container running states via Proxmox REST API using least-privilege tokens.
   * **Reactive Ingress**: Receives webhook incident alerts from Uptime Kuma and live logs.
2. **Adaptive Threat Intelligence (CTI Watchdog)**:
   * Periodically ingests trusted threat streams (CISA KEV, GitHub Advisory, OSV.dev, FIRST EPSS).
   * Caches HTTP 304 ETags in local SQLite to maintain zero token waste.
   * Deterministic $O(1)$ SBOM matching against local service catalog.
   * Retroactive LogSQL forensic queries to VictoriaLogs to detect if an exploit path was probed in the past 30 days.
3. **Edge-Centric Semantic Observability & RCA Engine**:
   * Bridges the gap between passive logging and true AI observability with zero additional RAM footprint.
   * Leverages Traefik v3 structured JSON access logs (`OriginStatus`, `OriginDuration`) and an SSoT Dependency Topology DAG (`topology.json.example`).
   * When an ingress or container error spikes, Butler queries VictoriaLogs and feeds structured context into the AI Model Gateway (9Router) to perform instant Root Cause Analysis (RCA) and formulate safe mitigation actions before notifying the operator.
4. **Human-in-the-Loop (HITL) Safety Gate**:
   * Generates interactive Telegram proposal cards signed with **HMAC-SHA256 (300s TTL)**.
   * Critical IAM and protected services can NEVER be modified without human operator cryptographic sign-off.

---

## 🚀 Quickstart

1. **Configure Environment**:
   ```bash
   cp .env.example .env
   # Edit .env and supply your endpoints and HMAC secret
   ```

2. **Supply your Homelab SBOM**:
   ```bash
   cp config/sbom.json.example config/sbom.json
   # Define your container inventory, package versions, and exposure flags
   ```

3. **Run Verification**:
   ```bash
   python threat_engine.py
   ```

4. **Connect Your Own Executor**:
   ```python
   def ban(proposal):
       # Call your CrowdSec API here, then read the decision back.
       # Return True only when the decision is really present.
       ...

   engine.verify_and_execute_callback(proposal, signature, True, time.time(), executor=ban)
   ```
