"""RAG pipeline: chunking, vector store, retrieval for project plan analysis."""
import json
import re
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

import pandas as pd
import chromadb
from chromadb.config import Settings

from src.csv_parser import _normalize_columns
from config.settings import OUTPUT_DIR


class ProjectChunker:
    """Splits project plan detail sheets into meaningful chunks."""

    @staticmethod
    def chunk_detail_sheet(fp: Path) -> List[Dict[str, Any]]:
        chunks = []
        try:
            xls = pd.ExcelFile(fp, engine="openpyxl")
            sheets = {s.lower().replace(" ", "_"): s for s in xls.sheet_names}
            skip = {"summary", "comments"}
            detail_name = None
            for key, val in sheets.items():
                if key not in skip:
                    detail_name = val
                    break
            if not detail_name:
                return chunks

            detail = pd.read_excel(fp, sheet_name=detail_name)
            detail = _normalize_columns(detail)
            task_col = "task_name" if "task_name" in detail.columns else None
            phase_col = "phase/milestone" if "phase/milestone" in detail.columns else None
            status_col = "status" if "status" in detail.columns else None
            sched_col = "schedule_health" if "schedule_health" in detail.columns else None
            pct_col = "%_complete" if "%_complete" in detail.columns else None
            owner_col = "owner" if "owner" in detail.columns else None

            project_name = "Unknown"
            if task_col and not detail[task_col].empty:
                first = detail[task_col].dropna().iloc[0]
                project_name = str(first).replace("Zycus - ", "").replace("Zycus-", "").strip()

            for i, (_, row) in enumerate(detail.iterrows()):
                task = str(row.get(task_col, "")) if task_col else ""
                if not task or task.lower() in ("nan", "none", ""):
                    continue

                phase = str(row.get(phase_col, "")) if phase_col else ""
                status = str(row.get(status_col, "")) if status_col else ""
                sched = str(row.get(sched_col, "")) if sched_col else ""
                pct = row.get(pct_col, "")
                if pd.isna(pct):
                    pct = ""
                owner = str(row.get(owner_col, "")) if owner_col else ""

                chunk_text = f"Project: {project_name}"
                if phase:
                    chunk_text += f" | Phase: {phase}"
                chunk_text += f" | Task: {task}"
                if status:
                    chunk_text += f" | Status: {status}"
                if sched:
                    chunk_text += f" | Schedule: {sched}"
                if pct:
                    chunk_text += f" | Progress: {pct}%"
                if owner:
                    chunk_text += f" | Owner: {owner}"

                chunks.append({
                    "id": f"{project_name}_row_{i}",
                    "project": project_name,
                    "text": chunk_text,
                    "phase": phase,
                    "task": task,
                    "status": status,
                    "schedule": sched,
                    "progress": str(pct),
                    "owner": owner,
                    "row_index": i,
                    "source_file": fp.name,
                })
        except Exception:
            pass
        return chunks

    @staticmethod
    def chunk_csv(fp: Path) -> List[Dict[str, Any]]:
        from src.csv_parser import _detect_msproject_csv
        chunks = []
        try:
            df = pd.read_csv(fp)
            df = _normalize_columns(df)

            if _detect_msproject_csv(df):
                return ProjectChunker._chunk_msproject_csv(df, fp.name)

            for i, (_, row) in enumerate(df.iterrows()):
                name = str(row.get("project_name", ""))
                if not name or name.lower() in ("nan", "none", ""):
                    continue

                parts = [f"Project: {name}"]
                end = row.get("planned_end_date", "")
                curr = row.get("current_end_date", "")
                if end:
                    parts.append(f"Planned End: {end}")
                if curr:
                    parts.append(f"Current End: {curr}")
                budget = row.get("total_budget", "")
                spent = row.get("budget_spent", "")
                if budget:
                    parts.append(f"Budget: {budget}")
                if spent:
                    parts.append(f"Spent: {spent}")
                pct = row.get("pct_work_completed", "")
                if pct:
                    parts.append(f"Progress: {pct}%")
                blockers = row.get("active_blockers", "")
                if blockers and str(blockers).lower() not in ("nan", "none", ""):
                    parts.append(f"Blockers: {blockers}")
                sentiment = row.get("stakeholder_score", "")
                if sentiment:
                    parts.append(f"Sentiment: {sentiment}")

                chunks.append({
                    "id": f"{name}_row_{i}",
                    "project": name,
                    "text": " | ".join(parts),
                    "phase": "Overview",
                    "task": "Project Summary",
                    "status": "",
                    "schedule": "",
                    "progress": str(pct),
                    "owner": "",
                    "row_index": i,
                    "source_file": fp.name,
                })
        except Exception:
            pass
        return chunks

    @staticmethod
    def _chunk_msproject_csv(df, source_file: str) -> List[Dict[str, Any]]:
        chunks = []
        if "project_name" in df.columns and df["project_name"].notna().any():
            project_name = str(df["project_name"].dropna().iloc[0]).strip()
        elif "task_name" in df.columns and df["task_name"].notna().any():
            project_name = str(df["task_name"].dropna().iloc[0]).strip()
        else:
            project_name = "Unknown"
        project_name = project_name.replace("Zycus - ", "").replace("Zycus-", "").strip()

        task_col = "task_name" if "task_name" in df.columns else None
        phase_col = "phase/milestone" if "phase/milestone" in df.columns else None
        status_col = "status" if "status" in df.columns else None
        sched_col = "schedule_health" if "schedule_health" in df.columns else None
        pct_col = next((c for c in df.columns if c in ("%_complete", "pct_work_completed")), None)
        owner_col = "owner" if "owner" in df.columns else None
        blocker_col = "at_risk?" if "at_risk?" in df.columns else None

        for i, (_, row) in enumerate(df.iterrows()):
            task = str(row.get(task_col, "")) if task_col else ""
            if not task or task.lower() in ("nan", "none", ""):
                continue

            parts = [f"Project: {project_name}"]
            phase = str(row.get(phase_col, "")) if phase_col else ""
            if phase and phase.lower() not in ("nan", "none", ""):
                parts.append(f"Phase: {phase}")
            parts.append(f"Task: {task}")
            status = str(row.get(status_col, "")) if status_col else ""
            if status and status.lower() not in ("nan", "none", ""):
                parts.append(f"Status: {status}")
            sched = str(row.get(sched_col, "")) if sched_col else ""
            if sched and sched.lower() not in ("nan", "none", ""):
                sched_label = sched.title()
                parts.append(f"Schedule: {sched_label}")
            pct = row.get(pct_col, "")
            if pd.notna(pct):
                pct_str = str(pct).replace("%", "").strip()
                parts.append(f"Progress: {pct_str}%")
            pct_clean = str(pct).replace("%", "").strip() if pd.notna(pct) else ""
            owner = str(row.get(owner_col, "")) if owner_col else ""
            if owner and owner.lower() not in ("nan", "none", ""):
                parts.append(f"Owner: {owner}")
            blocker = str(row.get(blocker_col, "")) if blocker_col else ""
            if blocker and blocker.lower() not in ("nan", "none", ""):
                parts.append(f"Blocker: {blocker}")

            chunks.append({
                "id": f"{project_name}_task_{i}",
                "project": project_name,
                "text": " | ".join(parts),
                "phase": phase if phase and phase.lower() not in ("nan", "none", "") else "",
                "task": task,
                "status": status if status and status.lower() not in ("nan", "none", "") else "",
                "schedule": sched if sched and sched.lower() not in ("nan", "none", "") else "",
                "progress": pct_clean,
                "owner": owner if owner and owner.lower() not in ("nan", "none", "") else "",
                "row_index": i,
                "source_file": source_file,
            })
        return chunks


class VectorStore:
    """ChromaDB wrapper for storing and retrieving project chunks."""

    def __init__(self, persist_dir: str = ""):
        if not persist_dir:
            persist_dir = str(OUTPUT_DIR / "chroma_db")
        self.client = chromadb.PersistentClient(
            path=persist_dir,
            settings=Settings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name="project_chunks",
            metadata={"hnsw:space": "cosine"},
        )

    def index_chunks(self, chunks: List[Dict[str, Any]], batch_size: int = 100):
        if not chunks:
            return
        total = len(chunks)
        t0 = time.time()
        for i in range(0, total, batch_size):
            batch = chunks[i:i + batch_size]
            ids = [c["id"] for c in batch]
            texts = [c["text"] for c in batch]
            metadatas = [{k: str(v) for k, v in c.items() if k != "text"} for c in batch]
            bt0 = time.time()
            self.collection.add(documents=texts, ids=ids, metadatas=metadatas)
            bt = time.time() - bt0
            cum = time.time() - t0
            eta = (cum / (i + len(batch))) * (total - i - len(batch))
            print(f"    indexed {i + len(batch)}/{total} ({bt:.1f}s for batch, {cum:.0f}s elapsed, ~{eta:.0f}s eta)")

    def search(self, query: str, project: str = "", n_results: int = 10) -> List[Dict[str, Any]]:
        where = {"project": project} if project else None
        results = self.collection.query(
            query_texts=[query],
            n_results=n_results,
            where=where,
        )
        docs = []
        if results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if results["metadatas"] else {}
                docs.append({"text": doc, "metadata": meta})
        return docs

    def count(self) -> int:
        return self.collection.count()

    def delete_collection(self):
        self.client.delete_collection("project_chunks")
        self.collection = self.client.get_or_create_collection(name="project_chunks")


def build_rag_context(chunks: List[Dict[str, Any]], max_chars: int = 3000) -> str:
    """Build a compact context string from retrieved chunks."""
    lines = []
    total = 0
    for c in chunks:
        text = c["text"]
        meta = c.get("metadata", {})
        phase = meta.get("phase", "")
        prefix = f"[{phase}] " if phase and phase.lower() not in ("nan", "none", "") else ""
        line = prefix + text
        if total + len(line) > max_chars:
            break
        lines.append(line)
        total += len(line)
    return "\n".join(lines)


def index_all_projects(filepaths: List[str]) -> VectorStore:
    """Parse all project files, chunk, and index into vector store."""
    vs = VectorStore()
    vs.delete_collection()

    all_chunks = []
    for fp_str in filepaths:
        fp = Path(fp_str)
        if fp.suffix.lower() in (".xlsx", ".xls"):
            chunks = ProjectChunker.chunk_detail_sheet(fp)
        else:
            chunks = ProjectChunker.chunk_csv(fp)
        all_chunks.extend(chunks)
        print(f"  {fp.name}: {len(chunks)} chunks")

    vs.index_chunks(all_chunks)
    print(f"  Total: {len(all_chunks)} chunks indexed")
    return vs
