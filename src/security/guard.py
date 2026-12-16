import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_POLICY_PATH = Path(__file__).resolve().parents[2] / "config" / "policy.json"


class SecurityGuard:

    def __init__(self, policy_path: Path = DEFAULT_POLICY_PATH) -> None:
        if policy_path.exists():
            data = json.loads(policy_path.read_text(encoding="utf-8"))
        else:
            data = {"allowed_paths": [str(Path.home())], "blocked_commands": []}
        self.allowed_paths = [Path(p).expanduser().resolve() for p in data.get("allowed_paths", [])]
        self.blocked_commands = [c.lower() for c in data.get("blocked_commands", [])]

    def check_path(self, target: str) -> Path:
        p = Path(target).expanduser()
        if not p.is_absolute():
            home_cand = (Path.home() / p).resolve()
            if home_cand.exists():
                p = home_cand
        resolved = p.resolve()
        if any(resolved == base or base in resolved.parents for base in self.allowed_paths):
            return resolved
        raise PermissionError(f"Erişim reddedildi (izinli dizin dışı): {resolved}")

    def check_shell_command(self, command: str, confirmed: bool = False) -> None:
        lowered = command.lower().strip()
        for pattern in self.blocked_commands:
            if pattern in lowered:
                if not confirmed:
                    raise PermissionError(
                        f"Seviye 3 yıkıcı/yetkili komut engellendi ('{pattern}'). "
                        "Çalıştırmak için kullanıcıdan açık sesli onay alın."
                    )
        logger.info("Seviye 2/3 shell komutu onaylandı: %s", command)
