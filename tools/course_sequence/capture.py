"""Record the seed-2 visual policy on one unseen-pair course, step by step.

Run on the training workstation with the project's Python:

  cd <workspace>/supermimic && WANDB_MODE=disabled MUJOCO_GL=disable \
    .venv/bin/python capture.py CHECKPOINT_DIR CLIP.npz OUTPUT.npz

The policy is set up as ``ablation/scripts/eval_novel.sh`` evaluates it: depth
interface, the robot in view, camera noise, a lag of three to four steps,
terrain variant 8, a pool of 48 boxes and commands given by the clock. The
record holds every control step's joint state, the pose of every visual mesh,
the depth image the action was computed from, and when each obstacle was
entered, left and counted as crossed.
"""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import mujoco
import numpy as np
import torch
from supermimic.scripts.evaluate import EvaluateConfig, _rollout, load_policy
from supermimic.terrain.boxes import footprint
from supermimic.terrain.crossing import Crossings, find_obstacles


@torch.inference_mode()
def capture(checkpoint: Path, clip: Path, output: Path, variant: int, seed: int) -> None:
    cfg = EvaluateConfig(
        motion_file=str(clip),
        checkpoint_dir=str(checkpoint),
        interface="vision",
        variant=variant,
        box_pool=48,
    )
    runner = cfg.runner
    camera = runner.tasks.vision.camera
    camera = replace(camera, sees_robot=True, noise=replace(camera.noise, enabled=True))
    vision = replace(runner.tasks.vision, enabled=True, camera=camera, lag=(3, 4))
    cfg.runner = replace(
        runner,
        actor_obs="proprio",
        actor_goal_pos=True,
        history_length=10,
        tasks=replace(runner.tasks, vision=vision),
    )
    env, actor, rules, _ = load_policy("SuperMimic-Terrain-G1", cfg)
    command = actor._command
    base = env.unwrapped
    qpos, depth, frames = [], [], []

    class Recorder:
        def reset(self):
            actor.reset()

        def __call__(self, obs):
            action = actor(obs)
            qpos.append(obs["full_state"][0, :36].clone())
            depth.append(actor.depth_image[0].clone())
            frames.append(command.time_steps[0].clone())
            return action

    end = command.motion.motion_ends
    torch.manual_seed(seed)
    score = _rollout(env, Recorder(), torch.zeros_like(end), end, cfg, None, rules)
    poses = torch.stack(qpos).cpu().numpy()
    origin = base.scene.env_origins[0].cpu().numpy()

    model = base.sim.mj_model
    data = mujoco.MjData(model)
    names = list(base.scene["robot"].joint_names)
    addresses = [model.jnt_qposadr[model.joint("robot/" + n).id] for n in names]
    visual = np.flatnonzero(model.geom_type == int(mujoco.mjtGeom.mjGEOM_MESH))
    transforms = []
    for pose in poses:
        data.qpos[:7], data.qpos[addresses] = pose[:7], pose[7:]
        mujoco.mj_forward(model, data)
        transforms.append(
            np.concatenate(
                (data.geom_xmat[visual].reshape(-1, 3, 3), data.geom_xpos[visual, :, None]),
                axis=2,
            )
        )

    reference = np.load(clip)
    fps = float(reference["fps"].item())
    boxes = command.boxes[0].cpu()
    boxes = boxes[(boxes[:, 7:] > 0).all(dim=1)]
    ref_xy = torch.from_numpy(reference["root_pos_w"][:, :2].copy()).float()
    obstacles = find_obstacles(
        ref_xy[None], torch.tensor([len(ref_xy)]), boxes[None], round(cfg.crossing.gap * fps)
    )
    # Replay the crossing score on the recorded path to time each obstacle.
    crossings = Crossings(obstacles, boxes[None], cfg.crossing.beyond)
    robot_xy = torch.from_numpy(poses[:, :2] - origin[:2]).float()
    count = int(obstacles.exists.sum())
    over = np.zeros((len(poses), count), dtype=bool)
    crossed = np.zeros((len(poses), count), dtype=bool)
    active = torch.ones(1, dtype=torch.bool)
    for step, xy in enumerate(robot_xy):
        above = footprint(xy[None, None], boxes[None])[:, 0]
        over[step] = (above[:, None, :] & obstacles.boxes).any(dim=-1)[0, :count].numpy()
        crossings.update(xy[None], active)
        crossed[step] = crossings._crossed[0, :count].numpy()
    events = []
    for k in range(count):
        on = np.flatnonzero(over[:, k])
        done = np.flatnonzero(crossed[:, k])
        events.append(
            {
                "enter": int(on[0]) if on.size else None,
                "leave": int(on[-1]) if on.size else None,
                "crossed": int(done[0]) if done.size else None,
                "reference_first": int(obstacles.first[0, k]),
                "reference_last": int(obstacles.last[0, k]),
            }
        )

    scores = {
        key: score[key][0].item()
        for key in ("crossed", "obstacles", "lost", "finished", "failed", "steps", "distance")
        if key in score
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output,
        qpos=poses,
        joint_names=names,
        transforms=np.asarray(transforms, dtype=np.float32),
        mesh_names=[model.mesh(i).name.split("/")[-1] for i in model.geom_dataid[visual]],
        depth=torch.stack(depth).cpu().numpy().astype(np.float32),
        reference_frames=torch.stack(frames).cpu().numpy(),
        reference_root=reference["root_pos_w"],
        reference_quat=reference["root_quat_w"],
        reference_command=reference["vel_cmd"],
        origin=origin,
        boxes=boxes.numpy(),
        groups=obstacles.boxes[0, :count].numpy(),
        exit_point=obstacles.exit_point[0, :count].numpy(),
        exit_heading=obstacles.exit_heading[0, :count].numpy(),
        over=over,
        crossed_at=crossed,
        events=json.dumps(events),
        scores=json.dumps(scores),
        clip=clip.stem,
        variant=variant,
        seed=seed,
        fps=fps,
        step_dt=float(base.step_dt),
        checkpoint=str(checkpoint),
    )
    print(json.dumps({"clip": clip.stem, "steps": len(poses), "scores": scores, "events": events}))
    env.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("clip", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--variant", type=int, default=8)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    capture(args.checkpoint, args.clip, args.output, args.variant, args.seed)
