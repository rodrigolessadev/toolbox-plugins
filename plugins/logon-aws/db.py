"""Camada de persistência SQLite do plugin Logon AWS & Port Forwarding.

Armazena presets de conexões RDS na tabela ``plugin_logon_aws_connections`` dentro
do banco SQLite central do Toolbox (Abordagem B - Toolbox #96 e #97).
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

try:
    from shared import db_utils as _shared_db_utils
except ImportError:
    try:
        from plugins.shared import db_utils as _shared_db_utils
    except ImportError:
        _shared_db_utils = None


def _resolve_central_db_path() -> Path:
    if _shared_db_utils is not None:
        return _shared_db_utils.get_central_db_path()
    if sys.platform == "win32" and "APPDATA" in os.environ:
        base_dir = Path(os.environ["APPDATA"]) / "com.toolbox.desktop"
    else:
        base_dir = Path.home() / ".toolbox"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir / "toolbox.db"


class LogonAwsDatabase:
    """Repositório SQLite para presets de conexão RDS do plugin Logon AWS."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = Path(db_path) if db_path else _resolve_central_db_path()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        """Inicializa de forma idempotente a tabela e índices do plugin."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS plugin_logon_aws_connections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    aws_profile TEXT NOT NULL,
                    rds_hostname TEXT NOT NULL DEFAULT '',
                    rds_port INTEGER NOT NULL DEFAULT 5432,
                    local_port INTEGER NOT NULL DEFAULT 56789,
                    region TEXT NOT NULL DEFAULT 'sa-east-1',
                    is_last_used INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_logon_aws_connections_profile
                    ON plugin_logon_aws_connections (aws_profile)
                """
            )

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "name": row["name"],
            "aws_profile": row["aws_profile"],
            "rds_hostname": row["rds_hostname"],
            "rds_port": int(row["rds_port"]),
            "local_port": int(row["local_port"]),
            "region": row["region"],
            "is_last_used": bool(row["is_last_used"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _parse_port(value: Any, default: Optional[int], label: str) -> int:
        if value in ("", None):
            if default is not None:
                return default
            raise ValueError(f"Por favor, informe uma {label} válida (1-65535).")
        try:
            port_num = int(value)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Por favor, informe uma {label} válida (1-65535).") from exc
        if port_num < 1 or port_num > 65535:
            raise ValueError(f"Por favor, informe uma {label} válida (1-65535).")
        return port_num

    def migrate_legacy_config(self, legacy_config_path: Path) -> bool:
        """Migra uma configuração legada de config.json caso a tabela ainda esteja vazia."""
        if not legacy_config_path or not legacy_config_path.is_file():
            return False

        try:
            raw = json.loads(legacy_config_path.read_text(encoding="utf-8"))
        except Exception:
            return False

        if not isinstance(raw, dict):
            return False

        profile = str(raw.get("profile") or "").strip()
        raw_local_port = raw.get("local_port", "")
        if not profile and raw_local_port in ("", None):
            return False

        try:
            local_port = self._parse_port(raw_local_port, default=56789, label="porta local")
        except ValueError:
            local_port = 56789

        with self._connect() as conn:
            count_row = conn.execute(
                "SELECT COUNT(*) AS total FROM plugin_logon_aws_connections"
            ).fetchone()
            if count_row and int(count_row["total"]) > 0:
                return False

            preset_name = profile or "Padrão"
            aws_profile = profile or "default"
            conn.execute(
                """
                INSERT INTO plugin_logon_aws_connections (
                    name, aws_profile, rds_hostname, rds_port, local_port, region, is_last_used
                ) VALUES (?, ?, '', 5432, ?, 'sa-east-1', 1)
                """,
                (preset_name, aws_profile, local_port),
            )
            return True

    def list_connections(self) -> List[Dict[str, Any]]:
        """Lista todas as conexões salvas ordenadas pela última usada e nome."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, aws_profile, rds_hostname, rds_port, local_port,
                       region, is_last_used, created_at, updated_at
                FROM plugin_logon_aws_connections
                ORDER BY is_last_used DESC, LOWER(name) ASC
                """
            ).fetchall()
            return [self._row_to_dict(row) for row in rows]

    def get_last_used(self) -> Optional[Dict[str, Any]]:
        """Retorna a última conexão utilizada ou a primeira disponível."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, name, aws_profile, rds_hostname, rds_port, local_port,
                       region, is_last_used, created_at, updated_at
                FROM plugin_logon_aws_connections
                ORDER BY is_last_used DESC, updated_at DESC, id ASC
                LIMIT 1
                """
            ).fetchone()
            return self._row_to_dict(row) if row else None

    def save_connection(
        self,
        name: str,
        aws_profile: str,
        rds_hostname: str = "",
        rds_port: Any = 5432,
        local_port: Any = 56789,
        region: str = "sa-east-1",
        connection_id: Optional[int] = None,
        mark_last_used: bool = True,
    ) -> Dict[str, Any]:
        """Cria ou atualiza um preset de conexão RDS no SQLite central."""
        clean_name = str(name or "").strip()
        clean_profile = str(aws_profile or "").strip()
        clean_host = str(rds_hostname or "").strip()
        clean_region = str(region or "").strip() or "sa-east-1"

        if not clean_name:
            return {"success": False, "error": "Por favor, informe um nome para o preset de conexão."}
        if not clean_profile:
            return {"success": False, "error": "Por favor, informe o profile AWS."}

        try:
            parsed_rds_port = self._parse_port(rds_port, default=5432, label="porta RDS")
            parsed_local_port = self._parse_port(local_port, default=56789, label="porta local")
        except ValueError as exc:
            return {"success": False, "error": str(exc)}

        last_used_flag = 1 if mark_last_used else 0

        try:
            with self._connect() as conn:
                if mark_last_used:
                    conn.execute("UPDATE plugin_logon_aws_connections SET is_last_used = 0")

                if connection_id is not None:
                    cur = conn.execute(
                        """
                        UPDATE plugin_logon_aws_connections
                        SET name = ?,
                            aws_profile = ?,
                            rds_hostname = ?,
                            rds_port = ?,
                            local_port = ?,
                            region = ?,
                            is_last_used = ?,
                            updated_at = datetime('now')
                        WHERE id = ?
                        """,
                        (
                            clean_name,
                            clean_profile,
                            clean_host,
                            parsed_rds_port,
                            parsed_local_port,
                            clean_region,
                            last_used_flag,
                            int(connection_id),
                        ),
                    )
                    if cur.rowcount == 0:
                        return {"success": False, "error": "Preset de conexão não encontrado."}
                    row = conn.execute(
                        "SELECT * FROM plugin_logon_aws_connections WHERE id = ?",
                        (int(connection_id),),
                    ).fetchone()
                else:
                    conn.execute(
                        """
                        INSERT INTO plugin_logon_aws_connections (
                            name, aws_profile, rds_hostname, rds_port, local_port, region, is_last_used
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(name) DO UPDATE SET
                            aws_profile = excluded.aws_profile,
                            rds_hostname = excluded.rds_hostname,
                            rds_port = excluded.rds_port,
                            local_port = excluded.local_port,
                            region = excluded.region,
                            is_last_used = excluded.is_last_used,
                            updated_at = datetime('now')
                        """,
                        (
                            clean_name,
                            clean_profile,
                            clean_host,
                            parsed_rds_port,
                            parsed_local_port,
                            clean_region,
                            last_used_flag,
                        ),
                    )
                    row = conn.execute(
                        "SELECT * FROM plugin_logon_aws_connections WHERE name = ?",
                        (clean_name,),
                    ).fetchone()

            if not row:
                return {"success": False, "error": "Falha ao recuperar o preset salvo."}
            return {"success": True, "connection": self._row_to_dict(row)}
        except sqlite3.IntegrityError:
            return {"success": False, "error": f"Já existe um preset chamado '{clean_name}'."}
        except Exception as exc:
            return {"success": False, "error": f"Erro ao salvar preset no banco central: {exc}"}

    def mark_last_used(self, connection_id: int) -> bool:
        """Define a conexão informada como a última utilizada."""
        try:
            conn_id = int(connection_id)
        except (ValueError, TypeError):
            return False

        with self._connect() as conn:
            target = conn.execute(
                "SELECT id FROM plugin_logon_aws_connections WHERE id = ?",
                (conn_id,),
            ).fetchone()
            if not target:
                return False
            conn.execute("UPDATE plugin_logon_aws_connections SET is_last_used = 0")
            conn.execute(
                """
                UPDATE plugin_logon_aws_connections
                SET is_last_used = 1, updated_at = datetime('now')
                WHERE id = ?
                """,
                (conn_id,),
            )
            return True

    def delete_connection(self, connection_id: int) -> bool:
        """Remove um preset de conexão pelo ID."""
        try:
            conn_id = int(connection_id)
        except (ValueError, TypeError):
            return False

        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM plugin_logon_aws_connections WHERE id = ?",
                (conn_id,),
            )
            return cur.rowcount > 0
