"""AXIS A6 control service."""
import os

# OpenBLAS reserves per-thread buffers when numpy is imported: on this 24-core
# machine that is ~790 MB of private commit per process.  Several Python
# services share the box, so cap the pool before any submodule imports numpy.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
