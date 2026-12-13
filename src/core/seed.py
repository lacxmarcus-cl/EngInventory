"""First-run bootstrap: a handful of sample items (with generated placeholder photos) so the app is demo-ready."""
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from .app_logging import log
from .auth import User
from .inventory_service import InventoryService

_SAMPLES = [
    ("Digital Oscilloscope", "Measurement", "Rigol", "DS1054Z", "RG-0001", 3, "Good", "Lab 2 / Shelf A1", (52, 101, 164)),
    ("Digital Multimeter", "Measurement", "Fluke", "117", "FL-0117", 6, "Good", "Lab 2 / Drawer B3", (204, 153, 0)),
    ("Soldering Station", "Electronics", "Hakko", "FX-888D", "HK-0888", 4, "Good", "Lab 1 / Bench 4", (192, 57, 43)),
    ("Function Generator", "Electronics", "Keysight", "EDU33212A", "KS-3321", 2, "New", "Lab 2 / Shelf A2", (39, 174, 96)),
    ("Digital Caliper", "Mechanical", "Mitutoyo", "500-196-30", "MT-0196", 8, "Fair", "Workshop / Cabinet C", (142, 68, 173)),
    ("Torque Wrench", "Mechanical", "Tohnichi", "QL100N4", "TH-0100", 1, "Good", "Workshop / Cabinet D", (230, 126, 34)),
]


def _placeholder(path: Path, label: str, colour) -> None:
    im = Image.new("RGB", (400, 300), colour)
    ImageDraw.Draw(im).text((20, 130), label, fill="white")
    im.save(path)


def seed_sample_data(service: InventoryService, admin: User, marker: Path) -> bool:
    """Seed once (marker file prevents re-seeding after the admin deliberately empties the inventory)."""
    if marker.exists() or service.item_count() > 0:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        for name, cat, maker, model, serial, qty, cond, loc, colour in _SAMPLES:
            img = Path(tmp) / f"{serial}.png"
            _placeholder(img, name, colour)
            service.add_item(admin, dict(name=name, category=cat, manufacturer=maker, model=model, serial_no=serial,
                                         qty_total=qty, condition=cond, location=loc, date_acquired="2024-09-01"), img)
    marker.write_text("seeded", encoding="utf-8")
    log.info("seeded %d sample items", len(_SAMPLES))
    return True
