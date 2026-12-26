# ⚙️ Proxmox Fleet GitOps Reconciler & Zero-Spam State Synchronizer

> **Automated, Content-Addressable Drift Reconciliation with Age Zero-Knowledge Secret Encryption for Proxmox VE.**

---

## 📌 The Problem with Naive GitOps

In a homelab with 15-20+ LXC containers, naive periodic cron syncs (`git commit -am "periodic backup"`) cause:
1. **Commit Spam**: Hundreds of empty or trivial commits cluttering Git history every day.
2. **Secret Exposure**: Plaintext `.env` or password files committed to version control.
3. **Encryption Drift Loops**: Encrypting files with random nonces changes the ciphertext every cycle, creating fake diffs.

---

## 🛠️ The Architecture Solution

```mermaid
flowchart TD
    Cron["⏱️ Systemd Timer / Cron (*/15 min)"] --> Script["fleet-sync.sh"]
    Script --> Pull["pct pull Container Configs (Compose, INI, ENV)"]
    Script --> Hash["SHA-256 Secret Content Hash Check"]
    
    Hash -->|Hash Changed| Age["Age Zero-Knowledge Encryption (.age)"]
    Hash -->|Hash Identical| Skip["Skip Re-Encryption (Prevents Nonce Drift)"]
    
    Pull --> GitCheck["git status --porcelain"]
    Age --> GitCheck
    Skip --> GitCheck
    
    GitCheck -->|Dirty| Commit["git commit & push to GitOps Remote"]
    GitCheck -->|Clean| ZeroDrift["Exit 0: Zero Commit Spam"]
```

---

## 🚀 Setup Instructions

1. **Install Prerequisites on Hypervisor**:
   ```bash
   apt-get install -y git age
   ```

2. **Generate Age Keypair**:
   ```bash
   age-keygen -o /etc/homelab/recovery.key
   # Public key will be displayed: age1...
   ```

3. **Deploy the Script**:
   ```bash
   cp fleet-sync.sh.template /opt/gitops/fleet-sync.sh
   chmod +x /opt/gitops/fleet-sync.sh
   # Edit variables: GITOPS_DIR, CONTAINER_LIST, AGE_RECIPIENT
   ```

4. **Schedule via Cron**:
   ```bash
   # /etc/cron.d/fleet-gitops
   */15 * * * * root /opt/gitops/fleet-sync.sh >> /var/log/fleet-sync.log 2>&1
   ```

5. **Test It the Way Cron Runs It**:
   ```bash
   env -i PATH=/usr/bin:/bin HOME=/root /opt/gitops/fleet-sync.sh; echo "exit code: $?"
   ```
   A run from your own shell proves little, because your `PATH` is richer than cron's.

---

## ⚠️ Lesson from Operation: "0 Drift" Was Not a Backup

An earlier version ended each copy with `2>/dev/null || true`. Under cron, `pct` was not in `PATH`, so every copy failed in silence. The log kept reporting "0 drift" while container files stayed weeks old.

- Check for required commands at the start, and exit with an error when one is missing.
- Count failed copies and return a non-zero code, so the scheduler can raise an alert.
- Watch the age of the newest file per container, not only the exit code.
- Pull only files without plaintext secrets. Encrypt the rest with Age before `git add`.
