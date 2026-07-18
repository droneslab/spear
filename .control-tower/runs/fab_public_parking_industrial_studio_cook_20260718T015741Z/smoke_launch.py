#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time

import spear


parser = argparse.ArgumentParser()
parser.add_argument("--alias", required=True)
parser.add_argument("--map-path", required=True)
parser.add_argument("--seconds", type=float, default=6.0)
parser.add_argument("--output-json", required=True)


def main():
    args = parser.parse_args()
    executable = os.path.realpath(
        "/home/yashturkar/Workspace/spear/cpp/unreal_projects/SpearSim/Standalone-Development/Linux/SpearSim.sh"
    )

    config = spear.get_config()
    config.defrost()
    config.SPEAR.LAUNCH_MODE = "game"
    config.SPEAR.INSTANCE.GAME_EXECUTABLE = executable
    config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.renderoffscreen = None
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.OVERRIDE_GAME_DEFAULT_MAP = True
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.GAME_DEFAULT_MAP = args.map_path
    config.SPEAR.INSTANCE.INITIALIZE_CLIENT_MAX_TIME_SECONDS = 120.0
    config.freeze()

    result = {
        "alias": args.alias,
        "map_path": args.map_path,
        "executable": executable,
        "status": "started",
        "started_at": time.time(),
    }
    instance = None
    try:
        spear.configure_system(config=config)
        instance = spear.Instance(config=config)
        game = instance.get_game()
        result["connected"] = True
        result["world_name"] = game.world_service.get_current_world_name()
        deadline = time.time() + args.seconds
        frames = 0
        while time.time() < deadline:
            with instance.begin_frame():
                pass
            frames += 1
            time.sleep(0.05)
        result["frames"] = frames
        result["status"] = "success"
        return 0
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = repr(exc)
        return 1
    finally:
        result["finished_at"] = time.time()
        if instance is not None:
            try:
                instance.close(force=True)
            except Exception as exc:
                result["close_error"] = repr(exc)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, sort_keys=True)
            f.write("\n")
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    sys.exit(main())
