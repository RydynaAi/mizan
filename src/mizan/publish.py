"""Publish to Hugging Face: the static website to a Space, reports to a dataset.

Requires `huggingface_hub` (in the `ml` extra) and a write token in `HF_TOKEN`.
"""

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
from typing import Any

from mizan.batch import INDEX_NAME, ArchiveEntry, ArchiveIndex
from mizan.report.contract import PublishedReport
from mizan.report.render import render_markdown


def _api(token: str | None) -> Any:
    from huggingface_hub import HfApi  # noqa: PLC0415

    return HfApi(token=token or os.environ.get("HF_TOKEN"))


def dataset_base_url(repo_id: str, revision: str = "main") -> str:
    """Base URL the website uses to read a dataset archive."""
    return f"https://huggingface.co/datasets/{repo_id}/resolve/{revision}/"


def publish_site(folder: str | Path, space_id: str, token: str | None = None) -> str:
    """Upload a built website to a static Space, replacing its files."""
    api = _api(token)
    api.create_repo(space_id, repo_type="space", space_sdk="static", exist_ok=True)
    api.upload_folder(
        repo_id=space_id,
        repo_type="space",
        folder_path=str(folder),
        commit_message="Update Mizan website",
        delete_patterns=["assets/**", "data/**"],
    )
    return f"https://huggingface.co/spaces/{space_id}"


ZERO_GPU = "zero-a10g"
LIVE_FILES = ["app.py", "requirements.txt", "README.md"]


def publish_live(
    folder: str | Path,
    space_id: str,
    dataset_id: str | None = None,
    token: str | None = None,
) -> str:
    """Create or update the public ZeroGPU Gradio Space that runs live analysis.

    The Space is public so the website can call it without any token. No secret is
    stored in it; saving live reports to the dataset needs a token the owner adds by hand.
    """
    api = _api(token)
    api.create_repo(
        space_id,
        repo_type="space",
        space_sdk="gradio",
        space_hardware=ZERO_GPU,
        private=False,
        exist_ok=True,
    )
    api.update_repo_settings(space_id, repo_type="space", private=False)
    api.upload_folder(
        repo_id=space_id,
        repo_type="space",
        folder_path=str(folder),
        allow_patterns=LIVE_FILES,
        commit_message="Update Mizan live analysis",
    )
    if dataset_id:
        api.add_space_variable(space_id, "MIZAN_ARCHIVE_DATASET", dataset_id)
    if str(api.get_space_runtime(space_id).requested_hardware or "") != ZERO_GPU:
        api.request_space_hardware(space_id, ZERO_GPU)
    return f"https://huggingface.co/spaces/{space_id}"


def publish_archive(outputs: str | Path, dataset_id: str, token: str | None = None) -> str:
    """Upload a local report archive (index and every report) to a dataset."""
    api = _api(token)
    api.create_repo(dataset_id, repo_type="dataset", exist_ok=True)
    api.upload_folder(
        repo_id=dataset_id,
        repo_type="dataset",
        folder_path=str(outputs),
        allow_patterns=[INDEX_NAME, "*/*/report.json", "*/*/report.*.md"],
        commit_message="Update Mizan reports",
    )
    return dataset_base_url(dataset_id)


class DatasetArchive:
    """Saves each live report to a dataset and updates its index, for the website archive."""

    def __init__(self, dataset_id: str, token: str | None = None) -> None:
        self.dataset_id = dataset_id
        self.api = _api(token)

    def _index(self) -> ArchiveIndex:
        from huggingface_hub import hf_hub_download  # noqa: PLC0415
        from huggingface_hub.errors import EntryNotFoundError  # noqa: PLC0415

        try:
            path = hf_hub_download(
                self.dataset_id,
                INDEX_NAME,
                repo_type="dataset",
                token=self.api.token,
                force_download=True,
            )
        except EntryNotFoundError:
            from datetime import UTC, datetime  # noqa: PLC0415

            return ArchiveIndex(updated_at=datetime.now(UTC))
        return ArchiveIndex.model_validate_json(Path(path).read_text(encoding="utf-8"))

    def __call__(self, report: PublishedReport) -> ArchiveEntry:
        from huggingface_hub import CommitOperationAdd  # noqa: PLC0415

        folder = f"{report.ticker}/{report.as_of.isoformat()}"
        entry = ArchiveEntry(
            ticker=report.ticker,
            as_of=report.as_of,
            company=report.company,
            sector=report.sector,
            rating=report.rating,
            confidence=report.confidence,
            path=folder,
            generated_at=report.generated_at,
            llm=report.llm,
        )
        index = self._index()
        index.upsert(entry)
        files = {
            f"{folder}/report.json": report.model_dump_json(indent=2),
            INDEX_NAME: index.model_dump_json(indent=2),
        }
        for lang in report.languages:
            files[f"{folder}/report.{lang}.md"] = render_markdown(report, lang)
        ops = [
            CommitOperationAdd(path_in_repo=k, path_or_fileobj=io.BytesIO(v.encode("utf-8")))
            for k, v in files.items()
        ]
        self.api.create_commit(
            repo_id=self.dataset_id,
            repo_type="dataset",
            operations=ops,
            commit_message=f"Live report {report.ticker} {report.as_of}",
        )
        return entry


def pull_archive(dataset_id: str, dest: str | Path, token: str | None = None) -> Path:
    """Download the dataset archive (index and reports) into `dest`. Missing dataset is fine."""
    from huggingface_hub import snapshot_download  # noqa: PLC0415
    from huggingface_hub.errors import RepositoryNotFoundError  # noqa: PLC0415

    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(RepositoryNotFoundError):
        snapshot_download(
            dataset_id,
            repo_type="dataset",
            local_dir=str(dest),
            allow_patterns=[INDEX_NAME, "*/*/report.json", "*/*/report.*.md"],
            token=token or os.environ.get("HF_TOKEN"),
        )
    return dest
