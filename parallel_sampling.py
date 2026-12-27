import pandas as pd
import geopandas as gpd
import numpy as np
from shapely.geometry import Point
from tqdm import tqdm
from joblib import Parallel, delayed
import os
import glob

# =========================
# 单湖泊处理函数（必须在最外层）
# =========================
def process_one_lake(row, crs):
    lake_id = row["Lake_id"]

    lake = gpd.GeoDataFrame(
        [row],
        geometry="geometry",
        crs=crs
    )

    if lake.crs.is_geographic:
        lake = lake.to_crs(lake.estimate_utm_crs())

    geom = lake.geometry.iloc[0]

    # 外接矩形
    minx, miny, maxx, maxy = lake.total_bounds

    spacing = 300
    xs = np.arange(minx, maxx, spacing)
    ys = np.arange(miny, maxy, spacing)

    grid_points = [Point(x, y) for x in xs for y in ys]
    grid_gdf = gpd.GeoDataFrame(geometry=grid_points, crs=lake.crs)

    points_in_lake = gpd.sjoin(
        grid_gdf,
        lake,
        how="inner",
        predicate="within"
    )

    # -------------------------
    # 主轴 & 退化采样
    # -------------------------
    mrr = geom.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)

    edge_lengths = [
        Point(coords[i]).distance(Point(coords[i + 1]))
        for i in range(4)
    ]

    long_axis = max(edge_lengths)

    if len(points_in_lake) == 0 or long_axis < spacing:
        centroid = geom.centroid
        cx, cy = centroid.x, centroid.y

        for i in range(4):
            p1, p2 = Point(coords[i]), Point(coords[i + 1])
            if p1.distance(p2) == long_axis:
                main_dir = np.array([p2.x - p1.x, p2.y - p1.y])
                break

        main_dir /= np.linalg.norm(main_dir)
        n_steps = int(long_axis // spacing)

        fallback_points = [centroid]
        for k in range(-n_steps, n_steps + 1):
            if k == 0:
                continue
            fallback_points.append(
                Point(cx + k * spacing * main_dir[0],
                      cy + k * spacing * main_dir[1])
            )

        fallback_gdf = gpd.GeoDataFrame(
            geometry=fallback_points,
            crs=lake.crs
        )

        points_in_lake = gpd.sjoin(
            fallback_gdf,
            lake,
            how="inner",
            predicate="within"
        )

    if len(points_in_lake) == 0:
        return None

    pts = points_in_lake.to_crs(epsg=4326)
    pts["longitude"] = pts.geometry.x
    pts["latitude"] = pts.geometry.y
    pts["Lake_id"] = lake_id

    return pts[["Lake_id", "longitude", "latitude"]]


shp_files = glob.glob(
    r"../GLAKES/*.shp"
)
print(f"Found {len(shp_files)} shp files")


# =========================
# 主程序（Windows 必须）
# =========================
if __name__ == "__main__":

    n_jobs = max(os.cpu_count() - 1, 1)

    for lake_fp in shp_files:

        # lake_fp = r"C:\sustech_work\surface_water_color\2_data\1_GLAKES\GLAKES\GLAKES_as.shp"
        filename = os.path.basename(lake_fp).split(".")[0]
        print(f"Starting parallel lake sampling for {filename}")
        lake_total = gpd.read_file(lake_fp)

        lake_filter = lake_total[
            (lake_total["Area_bound"] >= 100)
        ]

        rows = list(lake_filter.iterrows())
        crs = lake_filter.crs

        results = Parallel(
            n_jobs=n_jobs,
            backend="loky"
        )(
            delayed(process_one_lake)(row, crs)
            for _, row in tqdm(rows)
        )

        # 合并结果
        results = [r for r in results if r is not None]
        final_df = pd.concat(results, ignore_index=True)

        final_df.to_csv(f"{filename}_sampling_points_300m_gt100km2.csv", index=False)

        print(f"{filename} Finished!")
