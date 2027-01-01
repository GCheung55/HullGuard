"""End-to-end streaming file pipeline and atomic I/O for HullGuard."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import IO, Any, Literal, overload

from hullguard._version import __version__
from hullguard.analyzer import analyze_file_pass1
from hullguard.config import HullGuardConfig
from hullguard.models import PipelineResult, PipelineStatus, RewriteCounters
from hullguard.rewriter import rewrite_stream
from hullguard.solver import compute_layer_flow_multipliers

_CHUNK_BYTES = 1024 * 1024


@overload
def _atomic_write_file(
    dst: Path,
    *,
    mode: Literal["wb"] = "wb",
    encoding: None = None,
    newline: None = None,
) -> AbstractContextManager[IO[bytes]]: ...


@overload
def _atomic_write_file(
    dst: Path,
    *,
    mode: Literal["w"],
    encoding: str = "utf-8",
    newline: str = "",
) -> AbstractContextManager[IO[str]]: ...


@contextmanager
def _atomic_write_file(
    dst: Path,
    *,
    mode: Literal["wb", "w"] = "wb",
    encoding: str | None = None,
    newline: str | None = None,
) -> Iterator[IO[Any]]:
    dst_real = dst.resolve() if dst.is_symlink() else dst
    try:
        existing_mode: int | None = os.stat(dst_real).st_mode & 0o777
    except FileNotFoundError:
        existing_mode = None

    dst_real.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    replaced = False
    try:
        with tempfile.NamedTemporaryFile(
            dir=dst_real.parent,
            prefix=".hullguard_",
            suffix=".tmp",
            delete=False,
            mode=mode,
            encoding=encoding,
            newline=newline,
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            yield tmp_fh.file
        if existing_mode is not None:
            os.chmod(tmp_path, existing_mode)
        else:
            cur_umask = os.umask(0o022)
            os.umask(cur_umask)
            os.chmod(tmp_path, 0o666 & ~cur_umask)
        os.replace(tmp_path, dst_real)
        replaced = True
    finally:
        if not replaced and tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _copy_verbatim_atomic(src: Path, dst: Path) -> None:
    with _atomic_write_file(dst, mode="wb") as tmp_fh, src.open("rb") as src_fh:
        shutil.copyfileobj(src_fh, tmp_fh, length=_CHUNK_BYTES)


def process_gcode_file(
    path: Path | str,
    cfg: HullGuardConfig,
    output_path: Path | str | None = None,
) -> PipelineResult:
    """Run HullGuard's two-pass streaming pipeline on a G-code file."""
    src_path = Path(path)
    dst_path = Path(output_path) if output_path is not None else src_path
    is_in_place = (output_path is None) or (dst_path.resolve() == src_path.resolve())

    def _finish_skip(reason: str, layers_analyzed: int = 0) -> PipelineResult:
        if not is_in_place:
            _copy_verbatim_atomic(src_path, dst_path)
        return PipelineResult(
            status=PipelineStatus.SKIPPED,
            reason=reason,
            layers_analyzed=layers_analyzed,
        )

    if not cfg.enabled:
        return _finish_skip("HullGuard disabled in configuration")

    analysis = analyze_file_pass1(src_path, cfg, stop_on_sentinel=True)
    if analysis.skip_reason is not None:
        return _finish_skip(analysis.skip_reason)
    stats = analysis.stats
    if len(stats) == 0:
        return _finish_skip("No layer markers found")
    line_ending = analysis.line_ending

    layer_flow_mults = compute_layer_flow_multipliers(stats, cfg)

    flow_active = cfg.solid_flow_mult < 1.0 and len(layer_flow_mults) > 0
    if not flow_active:
        return _finish_skip(
            "No transition layers required",
            layers_analyzed=len(stats),
        )

    effective_mults = layer_flow_mults
    counters = RewriteCounters()

    with (
        _atomic_write_file(dst_path, mode="w", encoding="utf-8", newline="") as tmp_fh,
        src_path.open("r", encoding="utf-8-sig", newline="") as src_fh,
    ):
        tmp_fh.writelines(
            rewrite_stream(
                src_fh,
                stats,
                effective_mults,
                cfg,
                version=__version__,
                line_ending=line_ending,
                counters=counters,
                assume_validated=True,
            )
        )

    return PipelineResult(
        status=PipelineStatus.APPLIED,
        reason="Applied HullGuard mitigations",
        layers_analyzed=len(stats),
        layers_flagged=tuple(sorted(effective_mults)),
        moves_flow_scaled=counters.moves_flow_scaled,
        g92_resyncs_emitted=counters.g92_resyncs_emitted,
    )
