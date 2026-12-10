# Measurements behind the featured figures

The first two charts reproduce the checkpoint curves in the synced Overleaf manuscript’s `figures/php_efficiency.pdf` and `figures/learning_paradigms.pdf`. Their captions and endpoint summaries appear in `sections/experiments/training_efficiency.tex`. The PHP figure was last changed in paper commit `5bcb541`, which draws PHP’s student as the mean of three seeds over their range. The joint-training and command-following charts further down use the data behind the manuscript’s `figures/joint_training.pdf` and `figures/command_following.pdf`.

For every checkpoint the chart data hold the mean elapsed GPU-hours and the mean successful trials, and for several seeds the lowest and highest score, which the charts shade. The plotted lines connect checkpoint means directly, with no temporal smoothing. The page offers no downloads; these notes and `data/featured.json` are the record. MuJoCo Warp training uses an RTX PRO 6000 Blackwell. A trial counts when the robot crosses all obstacles and finishes on its feet.

## PHP benchmark

This figure uses the three `b-ours-php-bundles-tracker-50k` seeds, the three reproduced `b-php-s1-student`, `b-php-s2-student` and `b-php-s3-student` runs, and the five teacher durations in `results/efficiency/fig3_php.csv`. Each clock-command score sums 20 held-out obstacle trials on each of two unseen terrain variants. Both methods are drawn as the mean of three seeds, and the shading spans the lowest and highest seed at each checkpoint. It is a range, not a standard deviation. Adding the five teachers’ durations shifts the PHP curve by 24.869 GPU-hours. Student training then lasts 15.963, 16.026 and 15.579 GPU-hours in seeds 1, 2 and 3, 15.856 on average.

SuperVisualMimic first scores 40/40 after 1.457, 1.262 and 1.576 GPU-hours in seeds 1, 2 and 3. These are individual first hits. The reproduced PHP score of 25/40 averages the last five checkpoints of all three seeds, 25.3 unrounded, spanning 38.6–40.7 total GPU-hours on the mean time axis. Those checkpoints score 27, 28, 28, 22 and 30 in seed 1, 26, 23, 24, 27 and 20 in seed 2, and 27, 26, 28, 28 and 16 in seed 3. The manuscript’s sentence of about 27 after 40.8 GPU-hours describes seed 1 alone. The released full-scale PHP policy also scored 40/40 in this evaluation. Its training cost is unpublished.

## Learning paradigms

The SuperVisualMimic curve uses the three `a-ours-probes-rerun-100k` seeds in `results/efficiency/fig8_training_variants.csv`. The DAgger, DAgger + PPO, model-based PPO and model-free PPO curves use the corresponding runs in `results/efficiency/fig2_methods.csv`. DAgger starts from the teacher’s decoder. DAgger + PPO trains the student from scratch. Each checkpoint first averages scores from clock commands and the progress-based route commander, then averages the three seed scores. Each student’s elapsed time includes its own teacher. The teacher phase ends at 4.0715 GPU-hours, midway between the two student methods’ initial plotted checkpoints.

Both PPO baselines have measured curves. They share a legend item and color in the PDF. The project site identifies them individually. The model-free PPO data extend past the figure’s 14-hour viewing window, and the chart data include the full run.

| Method | Manuscript score (of 185) | Last four checkpoint times, mean across seeds (GPU-hours) | Last single plotted checkpoint |
| --- | ---: | --- | ---: |
| SuperVisualMimic | 166.7 | 6.405–7.516 | 170.67 |
| DAgger + PPO | 128.8 | 11.403–12.287 | 128.17 |
| DAgger | 117.8 | 9.720–10.393 | 126.67 |

For DAgger, directly averaging the 12 unrounded scores in the final four checkpoints gives 117.875. Averaging the one-decimal per-seed summaries (117.2, 118.1, 118.2) gives 117.83, consistent with the manuscript’s displayed 117.8. The chart retains the measured checkpoint values.

## Joint training

The chart uses the 185-trial panel of `results/efficiency/fig1_ablation.csv` and `latent_alignment.csv` from the manuscript’s figure data. SuperVisualMimic is the three `a-ours-joint-tracker-100k` seeds. The visual policy alone is `a-ours-full-batch-100k-s1`, `r1-ours-full-batch-100k-s2` and `a-ours-full-batch-100k-s3`. No latent alignment is `f-nobc-s1` to `f-nobc-s3`. Each checkpoint averages its clock-command and progress-command scores, as in the manuscript’s figure.

The mean first reaches 150 of 185 at 5.010 GPU-hours with joint training and at 8.330 without the tracker, a ratio of 1.66. Without latent alignment the mean peaks at 147.2 and ends at 92.3. At the last checkpoint the three jointly trained seeds clear 16 and 15, 16 and 17, and 15 and 19 of the 19 high-roll trials under the two command schedules. Without the tracker one seed clears 15 and 15 and the other two clear none.

## Command following

The chart uses panels `a` and `c` of `results/efficiency/fig10_command_following.csv`: forward speed when “walk forward” changes to “run forward”, and turn rate when “walk forward” changes to “walk, turning left”. The robot is on flat ground with a scripted command schedule and no reference motion. Speed and turn rate are averaged over one stride centred on each instant and over ten clips of the change. The line is the mean over the final checkpoints of three seeds and the shading spans them. The dashed line is the command’s nominal value, the median of what the training references do under that command.

The 5% speed error and the 0.85 s settling time are the manuscript’s summary of `tables/table_command_following.tex`, where the three seeds’ mean speed errors are 3.7%, 3.8% and 6.3% and their median response times 0.82, 0.85 and 0.85 s.

## Rebuild and verify

From the website checkout, point the exporter at the experiment results and the synced manuscript figures.

```sh
python3 tools/build_featured.py /path/to/results/efficiency \
    --figure-data /path/to/figure_raw_data/data --verify /path/to/paper/figures
```

The exporter uses Python’s standard library. The optional verification step uses MuPDF’s `mutool` to read the original vector drawing commands and checks every visible mean, each complete uncertainty-band polygon, and the teacher-phase endpoints of the two headline charts against the computed data. The joint-training and command-following charts are not checked this way. The source CSVs round seed times to 0.001 hours.

| Verified manuscript PDF | SHA-256 |
| --- | --- |
| `php_efficiency.pdf` | `b5e5f968fbee22ce02fdc56adc2fbd3dde1147229aa39fc120744cad921ed7f3` |
| `learning_paradigms.pdf` | `ff074a8ec90444774cc3ee6884a61a064ac3a8fc2591786d59bf33153363ed1e` |
