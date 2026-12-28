# Examples

Runnable Python scripts demonstrating `symlease`:

- [`01_quickstart.py`](01_quickstart.py): Demonstrate `BODY_ONLY_PARALLEL` concurrent execution alongside AST signature delta classification and `verify_edit()`.
- [`02_real_world_pipeline.py`](02_real_world_pipeline.py): Trigger and block a 2-agent Cahill Serializable Snapshot Isolation `rw-antidependency` cycle (`T1 --rw--> T2 --rw--> T1`) with `@@CONFLICT reason=SSI_DANGEROUS_CYCLE`.
- [`03_edge_cases_and_benchmark.py`](03_edge_cases_and_benchmark.py): Benchmark and verify Pure Safe Rust vs Python 3-color DFS parity on a 41-agent dependency ring.
