"""Render the production Basic template with real Liberty and a synthetic grid."""

import argparse
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory


async def render(destination):
    with TemporaryDirectory(prefix="geogrid-liberty-") as directory:
        os.environ["GEOGRID_DB"] = str(Path(directory) / "fixture.db")
        os.environ["GEOGRID_MAP_PROVIDER"] = "openfreemap"
        os.environ["GEOGRID_MAP_STYLE"] = "liberty"
        os.environ.pop("GEOGRID_MAP_STYLE_URL", None)
        # Scope approval to this synthetic rendering process.
        os.environ["GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED"] = "true"
        from app.grid import make_grid
        from app.server_reports import basic_pdf

        scan = {
            "business_name": "Ensaio sintético Liberty",
            "keyword": "grade 3×3",
            "status": "done",
            "finished": "2026-12-15",
            "created": "2026-12-15",
            "grid_size": 3,
            "spacing_km": 1,
            "total": 9,
            "result_provider": "simulator",
            "points": [
                {"lat": point.lat, "lng": point.lng, "rank": index, "status": "ok"}
                for index, point in enumerate(make_grid(-23.55, -46.63, 3, 1), start=1)
            ],
        }
        result = await basic_pdf([scan])
        with destination.open("xb") as output:
            output.write(result.body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    asyncio.run(render(args.pdf))
