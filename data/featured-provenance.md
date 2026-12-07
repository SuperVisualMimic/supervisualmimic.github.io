# Measurements behind the featured figures

The two charts reproduce the checkpoint curves in the synced Overleaf manuscript’s `figures/php_efficiency.pdf` and `figures/learning_paradigms.pdf`. Their captions and endpoint summaries appear in `sections/experiments/training_efficiency.tex`. Both PDFs were last changed in paper commit `cad61ac`.

Each downloadable CSV gives the iteration, mean elapsed GPU-hours, mean successful trials and number of seeds. For multiple seeds the two additional columns give the lowest and highest score at that checkpoint. The plotted lines connect checkpoint means directly, with no temporal smoothing. MuJoCo Warp training uses an RTX PRO 6000 Blackwell. A trial counts when the robot crosses all obstacles and finishes on its feet.

## PHP benchmark

This figure uses the three `b-ours-php-bundles-tracker-50k` seeds, the reproduced `b-php-s1-student` run, and the five teacher durations in `results/efficiency/fig3_php.csv`. Each clock-command score sums 20 held-out obstacle trials on each of two unseen terrain variants. The single reproduced PHP run has no seed band. Adding the five teachers’ durations shifts its curve by 24.869 GPU-hours. Student training then lasts 15.963 GPU-hours.

SuperVisualMimic first scores 40/40 after 1.457, 1.262 and 1.576 GPU-hours in seeds 1, 2 and 3. These are individual first hits. The reproduced PHP score of 27/40 averages its last five checkpoints, spanning 38.698–40.832 total GPU-hours. Those checkpoints score 27, 28, 28, 22 and 30. The released full-scale PHP policy also scored 40/40 in this evaluation. Its training cost is unpublished.

## Learning paradigms

The SuperVisualMimic curve uses the three `a-ours-probes-rerun-100k` seeds in `results/efficiency/fig8_training_variants.csv`. The DAgger, DAgger + PPO, model-based PPO and model-free PPO curves use the corresponding runs in `results/efficiency/fig2_methods.csv`. DAgger starts from the teacher’s decoder. DAgger + PPO trains the student from scratch. Each checkpoint first averages scores from clock commands and the progress-based route commander, then averages the three seed scores. Each student’s elapsed time includes its own teacher. The teacher phase ends at 4.0715 GPU-hours, midway between the two student methods’ initial plotted checkpoints.

Both PPO baselines have measured curves. They share a legend item and color in the PDF. The project site identifies them individually. The model-free PPO data extend past the figure’s 14-hour viewing window, and the CSV includes the full run.

| Method | Manuscript score (of 185) | Last four checkpoint times, mean across seeds (GPU-hours) | Last single plotted checkpoint |
| --- | ---: | --- | ---: |
| SuperVisualMimic | 166.7 | 6.405–7.516 | 170.67 |
| DAgger + PPO | 128.8 | 11.403–12.287 | 128.17 |
| DAgger | 117.8 | 9.720–10.393 | 126.67 |

For DAgger, directly averaging the 12 unrounded scores in the final four checkpoints gives 117.875. Averaging the one-decimal per-seed summaries (117.2, 118.1, 118.2) gives 117.83, consistent with the manuscript’s displayed 117.8. The chart and CSV retain the measured checkpoint values.

## Rebuild and verify

From the website checkout, point the exporter at the experiment results and the synced manuscript figures.

```sh
python3 tools/build_featured.py /path/to/results/efficiency --verify /path/to/paper/figures
```

The exporter uses Python’s standard library. The optional verification step uses MuPDF’s `mutool` to read the original vector drawing commands and checks every visible mean, each complete uncertainty-band polygon, and the teacher-phase endpoints against the computed data. The source CSVs round seed times to 0.001 hours.

| Verified manuscript PDF | SHA-256 |
| --- | --- |
| `php_efficiency.pdf` | `2084a93b67bcaa99b7f17abcaac8dd61a7ae66087cc05f69f5b53610b9ab9aab` |
| `learning_paradigms.pdf` | `ff074a8ec90444774cc3ee6884a61a064ac3a8fc2591786d59bf33153363ed1e` |
