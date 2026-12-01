"""
Config Loader Condiviso — Progetti Varie/
=========================================
Carica la configurazione da DUE file:

  1. <Varie>/shared/config_shared.yaml   — parametri business condivisi
  2. <progetto>/config.yaml              — parametri specifici del progetto

E' merge: le chiavi locali sovrascrivono quelle condivise (utile solo se
un progetto vuole DAVVERO un override locale, altrimenti le sezioni
shared non devono apparire nel config locale).

La save() conosce quali sezioni sono condivise e scrive nel file giusto,
preservando i commenti originali tramite ruamel.yaml.

USO TIPICO (dal config.py di un progetto):

    from shared.config_loader import ConfigLoader
    loader = ConfigLoader(local_config_path=Path(__file__).parent / "config.yaml")
    cfg = loader.load()
    ...
"""

import hashlib
from datetime import datetime
from pathlib import Path
from threading import Lock

from ruamel.yaml import YAML

SHARED_ROOT = Path(__file__).parent
SHARED_YAML = SHARED_ROOT / "config_shared.yaml"
SECRETS_YAML = SHARED_ROOT / "secrets.yaml"
BACKUP_DIR = SHARED_ROOT / ".backups"

# Sezioni che vivono SOLO in secrets.yaml (mai in un file versionato).
# Non vengono mai riscritte dal salvataggio: `save()` le scarta.
PROTECTED_SECTIONS = {
    "database",
}

# Sezioni che vivono nel file condiviso
SHARED_SECTIONS = {
    "negozi_speciali",
    "causali",
    "brand_propri",
    "esclusioni_core",
    "stagioni",
    "capienza_categorie",
    "hr",
}

# Sezioni che vivono nel file locale del progetto
# (tutto quello che non e' in SHARED_SECTIONS)


def _new_yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.indent(mapping=2, sequence=2, offset=0)
    y.width = 4096
    return y


def _to_plain(obj):
    """Converte CommentedMap/CommentedSeq in dict/list nativi."""
    if isinstance(obj, dict):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_plain(v) for v in obj]
    return obj


class ConfigLoader:
    """Loader che merge config_shared.yaml + <progetto>/config.yaml.

    Usa un'istanza per progetto (passando il path del suo config locale).
    """

    def __init__(self, local_config_path: Path | str):
        self.local_path = Path(local_config_path)
        self.shared_path = SHARED_YAML
        self.secrets_path = SECRETS_YAML
        self._yaml = _new_yaml()
        self._cache_secrets = None
        self._cache_shared = None
        self._cache_local = None
        self._cache_merged: dict | None = None
        self._lock = Lock()

    # ------ load ----------------------------------------------------

    def _load_one(self, path: Path):
        if not path.exists():
            return None
        with open(path, "r", encoding="utf-8") as f:
            return self._yaml.load(f)

    def load(self, force_reload: bool = False) -> dict:
        """Ritorna il dizionario merged (plain dict).

        Ordine di merge: secrets.yaml -> config_shared.yaml -> config.yaml locale.
        """
        with self._lock:
            if self._cache_merged is None or force_reload:
                if not self.secrets_path.exists():
                    raise FileNotFoundError(
                        f"Manca il file dei segreti: {self.secrets_path}\n"
                        f"Copiare '{SHARED_ROOT / 'secrets.example.yaml'}' come "
                        f"'secrets.yaml' nella stessa cartella e compilarlo con le "
                        f"credenziali del database. Il file non va mai versionato."
                    )
                self._cache_secrets = self._load_one(self.secrets_path) or {}
                self._cache_shared = self._load_one(self.shared_path) or {}
                self._cache_local = self._load_one(self.local_path) or {}
                merged = {}
                # Prima i segreti, poi shared, poi local sovrascrive (solo per
                # sezioni non shared riportate per retro-compat o override voluto)
                merged.update(_to_plain(self._cache_secrets))
                merged.update(_to_plain(self._cache_shared))
                local_plain = _to_plain(self._cache_local)
                for k, v in local_plain.items():
                    merged[k] = v
                self._cache_merged = merged
            return self._cache_merged

    def reload(self) -> dict:
        return self.load(force_reload=True)

    # ------ save ----------------------------------------------------

    @staticmethod
    def _apply_updates(dst, src):
        """Merge ricorsivo che preserva commenti in dst (ruamel)."""
        if isinstance(dst, dict) and isinstance(src, dict):
            for k in list(dst.keys()):
                if k not in src:
                    del dst[k]
            for k, v in src.items():
                if k in dst and isinstance(dst[k], (dict, list)):
                    ConfigLoader._apply_updates(dst[k], v)
                else:
                    dst[k] = v
        elif isinstance(dst, list) and isinstance(src, list):
            dst.clear()
            dst.extend(src)

    def _save_file(self, path: Path, new_data: dict):
        """Salva una porzione di config nel file specificato (preserva commenti)."""
        if path.exists():
            # Backup: in .backups/ (cartella esclusa da git), con timestamp.
            # NON accanto al file originale: un `config.yaml.bak` a fianco del
            # sorgente e' finito piu' volte a un passo dall'essere versionato.
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            (BACKUP_DIR / f"{path.stem}_{stamp}{path.suffix}").write_bytes(path.read_bytes())
            with open(path, "r", encoding="utf-8") as f:
                commented = self._yaml.load(f)
            if commented is None:
                commented = new_data
            else:
                ConfigLoader._apply_updates(commented, new_data)
        else:
            commented = new_data
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            self._yaml.dump(commented, f)

    def save(self, new_config: dict) -> dict:
        """Splitta new_config per sezione e salva in shared/local, rispettando
        i permessi. Ritorna il nuovo merged."""
        with self._lock:
            # Le sezioni protette (credenziali) non vengono MAI riscritte da qui:
            # vivono solo in secrets.yaml e si modificano a mano. Senza questo
            # filtro finirebbero nel config.yaml locale del progetto.
            saveable = {k: v for k, v in new_config.items() if k not in PROTECTED_SECTIONS}
            shared_part = {k: v for k, v in saveable.items() if k in SHARED_SECTIONS}
            local_part = {k: v for k, v in saveable.items() if k not in SHARED_SECTIONS}

            self._save_file(self.shared_path, shared_part)
            self._save_file(self.local_path, local_part)

            # Invalida cache
            self._cache_merged = None
            return self.load(force_reload=True)

    # ------ helpers -------------------------------------------------

    def get(self, path: str, default=None):
        """Accesso dot-separato: get('database.server')."""
        cur = self.load()
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur

    def get_store_id_by_role(self, role: str) -> int | None:
        for n in self.get("negozi_speciali", []) or []:
            if isinstance(n, dict) and n.get("ruolo") == role:
                return n.get("store_id")
        return None

    def get_store_ids_by_role(self, role: str) -> list[int]:
        return [n["store_id"] for n in (self.get("negozi_speciali") or [])
                if isinstance(n, dict) and n.get("ruolo") == role and "store_id" in n]

    # ------ auth ----------------------------------------------------

    @staticmethod
    def hash_password(plain: str) -> str:
        return hashlib.sha256(plain.encode("utf-8")).hexdigest()

    def verify_admin(self, username: str, password: str) -> bool:
        cfg_user = self.get("admin.username", "admin")
        cfg_hash = self.get("admin.password_hash", "")
        if not cfg_hash:
            return False
        return username == cfg_user and self.hash_password(password) == cfg_hash

    # ------ materialize constants -----------------------------------

    def materialize_constants(self) -> dict:
        """Calcola tutte le costanti scalari usate dal codice legacy."""
        c = self.load()
        db = c["database"]
        opt = c.get("ottimizzazione", {})
        flask_cfg = c.get("flask", {})
        log_cfg = c.get("logging", {})
        hr = c.get("hr", {})

        connection_db = db.get("connection_db") or db.get("database") or "Viste_di_servizio"
        data_db = db.get("data_db", "at98db")
        views_db = db.get("views_db", "Viste_di_servizio")

        warehouse_id = self.get_store_id_by_role("warehouse") or 1
        ecommerce_id = self.get_store_id_by_role("ecommerce") or 921336451

        return {
            # Database
            "DB_SERVER": db["server"],
            "DB_DATABASE": connection_db,
            "DB_CONNECTION_DB": connection_db,
            "DB_DATA": data_db,
            "DB_VIEWS": views_db,
            "DB_USER": db["user"],
            "DB_PASSWORD": db["password"],
            "DB_DRIVER": db["driver"],
            # Ottimizzazione (se presente)
            "SETTIMANE_COPERTURA": opt.get("settimane_copertura", 2),
            "GIORNI_ANALISI_VENDITE": opt.get("giorni_analisi_vendite", 14),
            "MIN_PEZZI_TRASFERIMENTO": opt.get("min_pezzi_trasferimento", 5),
            "SELL_THROUGH_BEST_SELLER": opt.get("sell_through_best_seller", 0.70),
            "SELL_THROUGH_SLOW_MOVER": opt.get("sell_through_slow_mover", 0.20),
            # Negozi
            "WAREHOUSE_STORE_ID": warehouse_id,
            "ECOMMERCE_STORE_ID": ecommerce_id,
            # Causali
            "CAUSALI_VENDITA": tuple(c["causali"]["vendita"]["ids"]),
            "CAUSALI_INTERNE": tuple(c["causali"]["interne_centergross"]["ids"]),
            "CAUSALI_ESCLUSE": tuple(c["causali"]["escluse_da_stock"]["ids"]),
            "CONTAPERSONE_CAUSALE": c["causali"]["contapersone"]["ids"][0],
            # Brand / esclusioni
            "BRAND_PROPRI": tuple(c["brand_propri"]),
            "ESCLUSIONE_GRUPPO_SUPER": tuple(c["esclusioni_core"]["gruppo_super"]),
            "ESCLUSIONE_BRAND_SUPER": tuple(c["esclusioni_core"]["brand_super"]),
            # Stagioni
            "STAGIONE_PE_MESI": tuple(c["stagioni"]["pe_mesi"]),
            "STAGIONE_AI_MESI": tuple(c["stagioni"]["ai_mesi"]),
            # Capienza
            "CAPIENZA_CATEGORIA_MAP": {
                k: {"campo": v["campo"], "valori": tuple(v["valori"])}
                for k, v in c["capienza_categorie"].items()
            },
            # HR
            "ORE_SETTIMANALI_ADDETTO": hr.get("ore_settimanali_addetto", 40),
            # Logging / Flask (solo local)
            "LOG_DIR": log_cfg.get("log_dir", "logs"),
            "LOG_FILE": log_cfg.get("log_file", "app.log"),
            "FLASK_HOST": flask_cfg.get("host", "0.0.0.0"),
            "FLASK_PORT": flask_cfg.get("port", 5000),
            "FLASK_DEBUG": flask_cfg.get("debug", True),
        }
