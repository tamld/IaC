# 📊 Lightweight Observability Suite: VictoriaMetrics + VictoriaLogs + Grafana

> **System Design Focus**: High-Density, Low-Memory Telemetry Architecture for Homelabs and Resource-Constrained Edge Servers.

---

## 💡 The Core Analogy: The Jet Engine on a Bicycle

> Running enterprise observability (Prometheus TSDB + ElasticSearch/Loki + Java/JVM APM) on a single homelab Mini PC is like mounting a Boeing 747 jet engine on a bicycle. The engine consumes 4GB to 8GB of RAM just idling, generating heat and IOPS thrashing, leaving little memory for your actual applications.
>
> **The Victoria Suite is the precision electric motor**: Single self-contained Go binaries, zero JVM dependencies, and ultra-compressed block storage that sips **less than 200MB of RAM** while providing 100% PromQL compatibility.

---

## 🧠 The 3-Layer Cognitive Model (WHAT → HOW → WHY)

### 1. WHAT: The Architecture
A unified telemetry pipeline collecting both metrics (time-series) and logs (structured/unstructured events) into single-binary storage engines queried by Grafana.

```mermaid
flowchart TD
    subgraph Layer1_Sources["1️⃣ Data Producers (Edge & Nodes)"]
        NE["Node Exporter (:9100)<br/><i>CPU, RAM, Disk, Net</i>"]
        BA["Beszel Agent (:45876)<br/><i>Container Stats</i>"]
        RS["System RSyslog / Apps<br/><i>Syslog TCP/UDP :514</i>"]
    end

    subgraph Layer2_Storage["2️⃣ High-Efficiency Telemetry Core"]
        VM["VictoriaMetrics (:8428)<br/><b>TSDB Storage</b><br/><i>PromQL Compatible · Ingestion buffer</i>"]
        VL["VictoriaLogs (:9428)<br/><b>Log Ingestion Engine</b><br/><i>LogsQL · Block Compression</i>"]
    end

    subgraph Layer3_Action["3️⃣ Presentation & Closed-Loop Action"]
        Grafana["Grafana 11.x (:3000)<br/><i>Unified Visual Dashboards</i>"]
        Alert["⚡ Telegram Topic 4<br/><i>Closed-Loop Actionable Alerts</i>"]
    end

    NE -->|15s Prometheus Scrape| VM
    BA -->|Metrics Pipeline| VM
    RS -->|Raw Syslog Forwarding| VL
    VM -->|PromQL API| Grafana
    VL -->|LogsQL Plugin| Grafana
    Grafana -->|Webhook Fired| Alert
```

---

### 2. HOW: Data Ingestion & Query Flow

1. **Metrics Scraping (Pull Model)**: `victoriametrics` embeds a built-in Prometheus scraper (`-promscrape.config`). It directly polls target endpoints (Node Exporter, Traefik, apps) every 15s without needing a separate standalone Prometheus scraper container.
2. **Log Streaming (Push Model)**: Nodes forward syslog directly to `victorialogs` over TCP/UDP port `:514`. Logs are indexed and compressed on the fly into columnar block storage without needing heavy indexers (like Elastic Logstash or Loki Promtail).
3. **Unified Querying**: Grafana connects to VictoriaMetrics as a native Prometheus datasource and to VictoriaLogs via the official plugin, displaying correlation between metric spikes and error logs on the same time axis.

---

### 3. WHY: System Design Rationale & Trade-offs

```mermaid
flowchart LR
    A["Enterprise Observability"] -->|Conflates Scale with Value| B["Heavy Microservices (Loki, Prom, Alertmanager)"]
    B -->|High RAM & IO Thrashing| C["Resource Exhaustion on Mini PCs"]
    
    D["Homelab First-Principles"] -->|Function Over Framework| E["Single-Binary Victoria Engine"]
    E -->|10x Compression & <200MB RAM| F["High Headroom for Actual Workloads"]
```

#### Why VictoriaMetrics over Prometheus Server?
- **Memory Footprint**: Prometheus uses an in-memory chunk model that easily balloons under high cardinality (1GB–3GB RAM). VictoriaMetrics uses memory-mapped disk storage with a tiny RAM buffer (~60MB–100MB).
- **Embedded Scraper**: Prometheus requires separate binaries/exporters or complex federations. VictoriaMetrics bundles the scraper directly inside the storage binary.

#### Why VictoriaLogs over Loki / ElasticSearch?
- **Zero Heavy Inverted Indexes**: ElasticSearch requires huge RAM for inverted indices. Loki requires Promtail label synchronization and can struggle with high-cardinality streams. VictoriaLogs indexes log data into compressed columnar chunks, enabling instant full-text and regex search with **up to 10x disk compression** and zero index maintenance.

---

## 🚫 The Anti-Pattern: The "Dashboard Illusion"

> **The Trap**: Many homelabbers spend days building beautiful Grafana dashboards with 50+ gauges and charts, believing their system is now "monitored". 
> 
> **The Reality (RCA)**: A dashboard is **passive**. When your proxy crashes at 3:00 AM, nobody is looking at Grafana. **Observability without verified alert delivery is just entertainment.**
>
> **The Solution**: 
> 1. Keep dashboards simple (Key 4 Golden Signals: Latency, Traffic, Errors, Saturation).
> 2. Implement **Closed-Loop Alerting**: Ensure critical saturation thresholds (>90% Disk, >95% RAM) fire immediately to your operational notification channel with actionable rescue commands.
> 3. **AI-Native Root Cause Analysis (RCA)**: Pair VictoriaLogs with Traefik v3 structured JSON access logs (`OriginStatus`, `OriginDuration`) and an AI SRE Butler. When degradation occurs, the AI correlates ingress latency with internal container error logs to immediately diagnose the root cause (e.g. SQLite database locks vs. network drop) without manual triage.

---

## 🚀 Quick Deployment Guide

### 1. Configure Environment
```bash
cp .env.example .env
# Set your secure Grafana admin password
$EDITOR .env
```

### 2. Launch Stack
```bash
docker compose up -d
```

### 3. Configure Node Log Forwarding
Add this single line to `/etc/rsyslog.d/50-victorialogs.conf` on any Linux node or container:
```rsyslog
*.* action(type="omfwd" target="10.0.0.40" port="514" protocol="tcp"
           template="RSYSLOG_SyslogProtocol23Format"
           action.resumeRetryCount="100"
           queue.type="linkedList" queue.size="10000")
```
Then restart: `sudo systemctl restart rsyslog`.

The `template` line sends RFC 5424 messages, which include the time zone. If a device can only send the old format, set `VL_SYSLOG_TIMEZONE` in `.env` to that device's zone.

### 4. Verify the Clock
Do this on every node. A wrong time zone does not raise an error.
```bash
logger -t clockprobe "probe" && sleep 3 && date -u +%FT%TZ
curl -s http://10.0.0.40:9428/select/logsql/query \
  --data-urlencode 'query=app_name:clockprobe | sort by (_time) desc | limit 1 | fields _time, hostname'
```
The two times must match within a few seconds.

> **Lesson from operation:** a log store running in UTC received local-time messages without a zone. Most hosts were stamped 7 hours in the future, so every "last 5 minutes" query returned events from 7 hours earlier, and automation reacted to old incidents. A flag that accepts future timestamps (`-futureRetention`) had hidden the symptom.
>
> After restarting the log store, check every sender again. Some `rsyslog` clients kept a half-closed connection (`CLOSE-WAIT` in `ss -tn`) and stopped sending without an error until `rsyslog` was restarted.
