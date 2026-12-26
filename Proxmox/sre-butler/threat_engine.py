"""
Autonomous Homelab SRE Butler — Adaptive Threat Intelligence & In-Situ Defense Engine
Reusable Open Blueprint for Proxmox Homelab Security

Implemented here:
- Local SBOM matching (dictionary filter, no model call)
- HMAC-SHA256 signed, single-use approval with a 300 s lifetime
- Execution only through an executor you supply; without one nothing is executed

Not implemented, bring your own:
- Polling of CTI feeds (CISA KEV, GHSA, OSV.dev, EPSS)
- Log forensics, CrowdSec bans, pull requests, and Telegram delivery
"""

import os
import sys
import time
import json
import hmac
import hashlib
import secrets
import asyncio
import sqlite3
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Any, Tuple, Callable


DATA_DIR = Path(os.getenv("BUTLER_DATA_DIR", "./data"))
CONFIG_DIR = Path(os.getenv("BUTLER_CONFIG_DIR", "./config"))
DB_PATH = DATA_DIR / "threat_intel.db"
SBOM_PATH = CONFIG_DIR / "sbom.json"
# Without a configured secret, use a random one: a published default would let anyone forge approvals.
HMAC_SECRET = (os.getenv("BUTLER_HMAC_SECRET") or secrets.token_hex(32)).encode()

VICTORIALOGS_URL = os.getenv("VICTORIALOGS_URL", "http://10.0.0.16:9428")
ROUTER_URL = os.getenv("ROUTER_URL", "http://10.0.0.20:8080/v1")
ROUTER_API_KEY = os.getenv("ROUTER_API_KEY", "your-api-key")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
TOPIC_SECOPS = int(os.getenv("TOPIC_SECOPS", "1"))


@dataclass
class ThreatEvent:
    cve_id: str
    source: str
    target_software: str
    affected_version_range: str
    description: str
    cvss_score: float = 0.0
    epss_score: float = 0.0
    has_poc: bool = False
    first_seen: float = field(default_factory=time.time)


@dataclass
class ThreatProposal:
    proposal_id: str
    cve_id: str
    target_vmid: str
    target_service: str
    risk_level: str
    retroactive_matches: Optional[int]  # None: not checked
    recommended_action: str
    action_payload: Dict[str, Any]
    hmac_signature: str
    expires_at: float


class ThreatDefenseEngine:
    def __init__(self, db_path: Path = DB_PATH, sbom_path: Path = SBOM_PATH):
        self.db_path = db_path
        self.sbom_path = sbom_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.sbom_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self.sbom = self._load_sbom()
        self._used = set()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS http_etag_cache (
                    feed_url TEXT PRIMARY KEY,
                    etag TEXT,
                    last_modified TEXT,
                    last_polled REAL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS processed_threats (
                    cve_id TEXT PRIMARY KEY,
                    source TEXT,
                    software TEXT,
                    epss REAL,
                    matched_vmid TEXT,
                    action_taken TEXT,
                    created_at REAL
                )
            """)
            conn.commit()

    def _load_sbom(self) -> Dict[str, Any]:
        if self.sbom_path.exists():
            try:
                with open(self.sbom_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"[ERROR] Failed to load SBOM: {e}")
        return {}

    def match_sbom(self, threat: ThreatEvent) -> List[Tuple[str, str]]:
        matched = []
        target = threat.target_software.lower()
        for vmid, meta in self.sbom.items():
            name = meta.get("name", "").lower()
            packages = [p.lower() for p in meta.get("packages", [])]
            if target in name or any(target in pkg for pkg in packages):
                matched.append((vmid, meta.get("name", f"container {vmid}")))
        return matched

    def query_victorialogs_forensics(self, service_name: str, ioc_pattern: str) -> Optional[int]:
        """Return the number of hits, or None when no search ran. Never report 0 for "not checked"."""
        query = f'_time:30d host:{service_name} "{ioc_pattern}"'
        print(f"[FORENSIC] Not implemented. Suggested query: {query}")
        return None

    def generate_proposal(self, threat: ThreatEvent) -> Optional[ThreatProposal]:
        matches = self.match_sbom(threat)
        if not matches:
            return None

        target_vmid, target_svc = matches[0]
        past_hits = self.query_victorialogs_forensics(target_svc, "/api/v1/auth")

        if threat.has_poc or threat.epss_score > 0.3 or threat.cvss_score >= 9.0:
            risk = "CRITICAL"
            rec_action = "CROWDSEC_RULE_BAN"
            action_payload = {"type": "ban", "duration": "4h", "scope": "ip"}
        else:
            risk = "HIGH"
            rec_action = "GITOPS_PATCH_PR"
            action_payload = {"repo": "your-gitops-repository", "file": f"services/ct{target_vmid}/Dockerfile"}

        expires_at = time.time() + 300.0
        proposal_id = f"CTI-{threat.cve_id}-{int(time.time())}"

        sig = hmac.new(
            HMAC_SECRET,
            f"{proposal_id}:{threat.cve_id}:{rec_action}:{expires_at}".encode(),
            hashlib.sha256
        ).hexdigest()

        return ThreatProposal(
            proposal_id=proposal_id,
            cve_id=threat.cve_id,
            target_vmid=target_vmid,
            target_service=target_svc,
            risk_level=risk,
            retroactive_matches=past_hits,
            recommended_action=rec_action,
            action_payload=action_payload,
            hmac_signature=sig,
            expires_at=expires_at
        )

    def verify_and_execute_callback(self, proposal: ThreatProposal, signature: str, approved: bool, current_time: float,
                                    executor: Optional[Callable[[ThreatProposal], bool]] = None) -> Dict[str, Any]:
        """Verify the approval, then run executor(proposal). It must return True only after checking the effect."""
        if current_time > proposal.expires_at:
            return {"status": "REJECTED_EXPIRED", "reason": "TTL expired (> 300s)"}

        expected_sig = hmac.new(
            HMAC_SECRET,
            f"{proposal.proposal_id}:{proposal.cve_id}:{proposal.recommended_action}:{proposal.expires_at}".encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_sig):
            return {"status": "REJECTED_FORGERY", "reason": "HMAC signature verification failed"}

        if proposal.proposal_id in self._used:
            return {"status": "REJECTED_REPLAY", "reason": "Approval was already used"}
        self._used.add(proposal.proposal_id)

        if not approved:
            return {"status": "REJECTED_BY_OPERATOR", "proposal_id": proposal.proposal_id}

        result = {"proposal_id": proposal.proposal_id, "action": proposal.recommended_action}
        if executor is None:
            return {**result, "status": "APPROVED_NOT_EXECUTED", "reason": "No executor configured"}
        try:
            done = executor(proposal) is True
        except Exception as e:
            return {**result, "status": "EXECUTION_FAILED", "reason": type(e).__name__}
        return {**result, "status": "APPLIED_SUCCESS" if done else "EXECUTION_FAILED", "applied_at": current_time}


def self_test():
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    engine = ThreatDefenseEngine(db_path=tmp / "t.db", sbom_path=tmp / "sbom.json")
    engine.sbom = {"205": {"name": "svc-proxy", "packages": ["traefik:v3.1.2"]}}
    event = ThreatEvent(cve_id="CVE-2024-45410", source="GHSA", target_software="traefik",
                        affected_version_range="< v3.1.3", description="Header handling flaw in Traefik",
                        cvss_score=9.8, has_poc=True)

    def run(executor=None, signature=None, approved=True, late=0):
        engine._used.clear()
        p = engine.generate_proposal(event)
        return p, engine.verify_and_execute_callback(p, signature or p.hmac_signature, approved, time.time() + late, executor)["status"]

    def broken(_):
        raise RuntimeError

    assert engine.generate_proposal(event).retroactive_matches is None
    assert run()[1] == "APPROVED_NOT_EXECUTED"
    assert run(lambda p: True)[1] == "APPLIED_SUCCESS"
    assert run(lambda p: False)[1] == "EXECUTION_FAILED"
    assert run(broken)[1] == "EXECUTION_FAILED"
    assert run(lambda p: True, signature="0" * 64)[1] == "REJECTED_FORGERY"
    assert run(lambda p: True, late=301)[1] == "REJECTED_EXPIRED"
    assert run(lambda p: True, approved=False)[1] == "REJECTED_BY_OPERATOR"
    p, _ = run(lambda p: True)
    assert engine.verify_and_execute_callback(p, p.hmac_signature, True, time.time(), lambda p: True)["status"] == "REJECTED_REPLAY"
    print("Self-test passed: 9 checks")


if __name__ == "__main__":
    self_test()
