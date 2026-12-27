import numpy as np
import pandas as pd
import colour
import glob
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
import gc
from math import ceil


# 1. 加载查表并创建插值器（只需执行一次，建议写到主文件最前面）
lookup = np.load("dom_wave_lookup_N_400.npz")
x_grid = lookup['x_grid']
y_grid = lookup['y_grid']
dom_wave_table = lookup['dom_wave_table']

satellite = 'L7'
if satellite == 'L7':
    band_red = 'Rrs_661'
    band_green = 'Rrs_560'
    band_blue = 'Rrs_478'
elif satellite == 'L5':
    band_red = 'Rrs_660'
    band_green = 'Rrs_569'
    band_blue = 'Rrs_485'


def RGB_trans_xyz_hue(df):
    R = df[band_red].values
    G = df[band_green].values
    B = df[band_blue].values
    X = 2.7689 * R + 1.7517 * G + 1.1302 * B
    Y = 1.0000 * R + 4.5907 * G + 0.0601 * B
    Z = 0.0565 * G + 5.5943 * B
    total = X + Y + Z
    with np.errstate(divide='ignore', invalid='ignore'):
        x = np.where(total != 0, X / total, np.nan)
        y = np.where(total != 0, Y / total, np.nan)
        hue = np.arctan2((x - 1 / 3), (y - 1 / 3)) * 180 / np.pi
    return x, y, hue


def dominant_wavelength_nearest(x_arr, y_arr):
    # x_arr, y_arr: 一维ndarray
    ix = np.abs(x_arr[:, None] - x_grid).argmin(axis=1)
    iy = np.abs(y_arr[:, None] - y_grid).argmin(axis=1)
    # 防止nan越界
    valid = (ix >= 0) & (ix < len(x_grid)) & (iy >= 0) & (iy < len(y_grid))
    dom = np.full_like(x_arr, np.nan, dtype=float)
    dom[valid] = dom_wave_table[ix[valid], iy[valid]]
    return dom


def process_one_file(file):
    region_name = os.path.basename(file).split('_')[0]
    region_folder = os.path.join(output_root, region_name)
    os.makedirs(region_folder, exist_ok=True)
    print(f"处理区域: {region_name}")
    output_file = os.path.join(region_folder, f"{region_name}_allid.csv")
    if os.path.exists(output_file):
        print("this file is exists")
        return 0
    data = pd.read_csv(file)
    data = data.dropna(subset=[band_blue, band_green, band_red])
    data = data[(data[band_blue] >= 0) & (data[band_green] >= 0) & (data[band_red] >= 0)]

    data['x'], data['y'], data['hue'] = RGB_trans_xyz_hue(data)
    data['dominant_wavelength'] = dominant_wavelength_nearest(data['x'].values, data['y'].values)

    # id_counts = data['id'].value_counts()
    # valid_ids = id_counts[id_counts >= 30].index
    # data = data[data['id'].isin(valid_ids)]
    data = data[data['dominant_wavelength'] >= 380]
    data = data[data['dominant_wavelength'] <= 700]

    output_file = os.path.join(region_folder, f"{region_name}_allid.csv")
    data.to_csv(output_file, index=False)
    print(f"{region_name} 写出 {output_file} 完成")
    del data
    gc.collect()


def batch_run(files, batch_size=16):
    n_batches = ceil(len(files) / batch_size)
    for i in range(n_batches):
        batch = files[i*batch_size:(i+1)*batch_size]
        print(f"开始第 {i+1}/{n_batches} 批，共 {len(batch)} 个文件")
        with ProcessPoolExecutor(max_workers=batch_size) as pool:
            futures = [pool.submit(process_one_file, f) for f in batch]
            for future in as_completed(futures):
                future.result()
        print(f"第 {i+1} 批处理完成，已释放内存")

if __name__ == "__main__":
    oli_path = "/public/result_l7_zd/global_watercolor_river/"
    output_root = "/public/result_l7_zd/global_watercolor_river/point_result_l5"
    os.makedirs(output_root, exist_ok=True)
    oli_files = glob.glob(os.path.join(oli_path, "*.csv"))
    batch_run(oli_files, batch_size=32)   # 你可以试16, 24, 32，看内存曲线