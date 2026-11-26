"""Restaurar uma cópia de segurança no modo "juntar só o que falta".

Lê o ZIP criado em Cópia de segurança e insere apenas os registos cujo identificador já não
existe na base de dados. Nunca apaga nem altera registos existentes. Os ficheiros (fotos,
documentos…) que vierem no ZIP são repostos no Storage só se lá não estiverem."""
import json
import mimetypes
import zipfile
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, Enum, Numeric
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from .. import models
from .storage import restore_object, StorageError

MAX_UNCOMPRESSED = 2 * 1024 * 1024 * 1024  # 2 GB, contra ZIPs "bomba"


class RestoreError(Exception):
    pass


def open_backup(fileobj) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(fileobj)
    except zipfile.BadZipFile:
        raise RestoreError("O ficheiro não é um ZIP válido.")
    if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED:
        raise RestoreError("A cópia é demasiado grande para ser restaurada aqui.")
    names = set(z.namelist())
    if "manifesto.json" not in names or not any(n.startswith("dados/") for n in names):
        raise RestoreError("Este ZIP não é uma cópia de segurança Domvus (falta o manifesto ou a pasta dados/).")
    try:
        manifest = json.loads(z.read("manifesto.json"))
    except ValueError:
        raise RestoreError("O manifesto da cópia está danificado.")
    if manifest.get("aplicacao") != "Domvus":
        raise RestoreError("Este ZIP não foi criado pela aplicação Domvus.")
    return z


def _converter(col):
    t = col.type
    if isinstance(t, Enum) and t.enum_class is not None:
        return lambda v: t.enum_class(v)
    if isinstance(t, DateTime):
        return lambda v: datetime.fromisoformat(v) if isinstance(v, str) else v
    if isinstance(t, Date):
        return lambda v: date.fromisoformat(v[:10]) if isinstance(v, str) else v
    if isinstance(t, Numeric):
        return lambda v: Decimal(str(v))
    return lambda v: v


def _pk_key(table, row: dict):
    return tuple(str(row.get(c.name)) for c in table.primary_key.columns)


def _plan(db: Session, z: zipfile.ZipFile):
    """Para cada tabela (pela ordem das dependências): as linhas da cópia que faltam na BD."""
    out, unknown = [], []
    tables = {t.name: t for t in models.Base.metadata.sorted_tables}
    in_zip = {n[len("dados/"):-len(".json")] for n in z.namelist() if n.startswith("dados/") and n.endswith(".json")}
    unknown = sorted(in_zip - set(tables))
    for name, table in tables.items():
        if name not in in_zip or not table.primary_key.columns:
            continue
        try:
            rows = json.loads(z.read(f"dados/{name}.json"))
        except ValueError:
            raise RestoreError(f"A tabela {name} da cópia está danificada.")
        pk_cols = list(table.primary_key.columns)
        existing = {tuple(str(v) for v in r) for r in db.execute(table.select().with_only_columns(*pk_cols)).all()}
        missing = [r for r in rows if _pk_key(table, r) not in existing]
        out.append((table, len(rows), missing))
    return out, unknown


def _files(z: zipfile.ZipFile):
    return [i for i in z.infolist() if i.filename.startswith("ficheiros/") and not i.is_dir()]


def analyse(db: Session, z: zipfile.ZipFile) -> dict:
    manifest = json.loads(z.read("manifesto.json"))
    plan, unknown = _plan(db, z)
    return {
        "criada_em": manifest.get("criada_em"),
        "criada_por": manifest.get("criada_por"),
        "ambito": manifest.get("ambito"),
        "tables": [{"table": t.name, "in_backup": n, "missing": len(m)} for t, n, m in plan],
        "total_missing": sum(len(m) for _, _, m in plan),
        "files_in_backup": len(_files(z)),
        "unknown_tables": unknown,
    }


def apply(db: Session, z: zipfile.ZipFile) -> dict:
    plan, unknown = _plan(db, z)
    inserted, skipped, reasons = {}, {}, []
    for table, _, missing in plan:
        conv = {c.name: _converter(c) for c in table.columns}
        for row in missing:
            values = {}
            for k, v in row.items():
                if k in conv:  # colunas que já não existem são ignoradas
                    values[k] = None if v is None else conv[k](v)
            try:
                with db.begin_nested():
                    db.execute(table.insert().values(**values))
                inserted[table.name] = inserted.get(table.name, 0) + 1
            except (IntegrityError, DBAPIError, ValueError, TypeError) as e:
                skipped[table.name] = skipped.get(table.name, 0) + 1
                if len(reasons) < 15:
                    msg = str(getattr(e, "orig", e)).split("\n")[0][:160]
                    reasons.append(f"{table.name}: {msg}")
    db.flush()

    files = {"restored": 0, "existing": 0, "failed": []}
    for info in _files(z):
        rel = info.filename[len("ficheiros/"):]
        bucket, _, path = rel.partition("/")
        if not bucket or not path or ".." in rel.split("/"):
            continue
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        try:
            result = restore_object(bucket, path, z.read(info), ctype)
            files["restored" if result == "restored" else "existing"] += 1
        except StorageError as e:
            if len(files["failed"]) < 15:
                files["failed"].append(f"{rel}: {e}")
            else:
                files["failed"].append(rel)
    return {
        "inserted": inserted,
        "total_inserted": sum(inserted.values()),
        "skipped": skipped,
        "total_skipped": sum(skipped.values()),
        "skip_reasons": reasons,
        "files": files,
        "unknown_tables": unknown,
    }
