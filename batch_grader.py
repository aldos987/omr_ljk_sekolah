"""
Batch Processor untuk Koreksi Massal Ujian Siswa
Mendukung 2 Mode Format LJK (tanpa menghilangkan format lama):
1. Mode 4-Marker (A4 / F4 - 40 atau 45 Soal) -> omr_grader.py
2. Mode Tabel Bergaris (Tanpa Marker, misal 30 Soal 2 Tabel PG + Essay) -> omr_table_grader.py
"""

import os
import glob
import cv2
import pandas as pd
from omr_grader import load_template_config, find_corner_markers, calibrate_and_warp, grade_exam
from omr_table_grader import grade_table_exam


def parse_answer_key_file(filepath):
    """
    Membaca kunci jawaban dari file teks (.txt atau .csv).
    Format baris teks: 1:A atau 1,A atau berurutan: A, B, C, D...
    """
    key_dict = {}
    with open(filepath, "r", encoding="utf-8") as f:
        lines = f.readlines()

    q_counter = 1
    for line in lines:
        line = line.strip().upper()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            parts = line.split(":")
            if parts[0].strip().isdigit():
                key_dict[int(parts[0].strip())] = parts[1].strip()
        elif "," in line and any(ch in line for ch in ["A", "B", "C", "D", "E"]):
            parts = line.split(",")
            if len(parts) == 2 and parts[0].strip().isdigit():
                key_dict[int(parts[0].strip())] = parts[1].strip()
            else:
                for p in parts:
                    p = p.strip()
                    if p:
                        key_dict[q_counter] = p
                        q_counter += 1
        elif len(line) == 1 and line in ["A", "B", "C", "D", "E"]:
            key_dict[q_counter] = line
            q_counter += 1

    return key_dict


def _collect_images(input_folder):
    image_extensions = ["*.jpg", "*.jpeg", "*.png", "*.JPG", "*.JPEG", "*.PNG"]
    seen = set()
    image_files = []
    for ext in image_extensions:
        for path in glob.glob(os.path.join(input_folder, ext)):
            norm = os.path.normcase(os.path.abspath(path))
            if norm not in seen:
                seen.add(norm)
                image_files.append(path)
    image_files.sort()
    return image_files


def process_batch_exam(input_folder, config_path, answer_key, output_folder="hasil_koreksi"):
    """Memproses folder foto LJK untuk Format 4-Marker (A4/F4)."""
    os.makedirs(output_folder, exist_ok=True)
    crop_dir = os.path.join(output_folder, "identitas_siswa")
    os.makedirs(crop_dir, exist_ok=True)

    config = load_template_config(config_path)
    image_files = _collect_images(input_folder)

    if not image_files:
        print(f"[PERINGATAN] Tidak ditemukan gambar ujian di folder '{input_folder}'")
        return None

    print(f"[*] [Mode 4-Marker] Ditemukan {len(image_files)} lembar ujian. Memulai proses koreksi...")
    rekap_data = []

    for idx, img_path in enumerate(image_files, 1):
        filename = os.path.basename(img_path)
        base_name = os.path.splitext(filename)[0]
        print(f"[{idx}/{len(image_files)}] Memproses: {filename} ...", end=" ")

        try:
            image = cv2.imread(img_path)
            if image is None:
                print("GAGAL (File gambar rusak)")
                continue

            markers = find_corner_markers(image)
            warped = calibrate_and_warp(image, markers, config, target_width=1240)
            result = grade_exam(warped, config, answer_key)

            annotated_path = os.path.join(output_folder, f"hasil_{base_name}.png")
            cv2.imwrite(annotated_path, result["annotated_image"])

            id_crop_path = os.path.join(crop_dir, f"identitas_{base_name}.png")
            cv2.imwrite(id_crop_path, result["identity_crop"])

            row = {
                "No": idx,
                "Nama File": filename,
                "Nilai Akhir": result["score"],
                "Benar": result["benar"],
                "Salah": result["salah"],
                "Kosong": result["kosong"],
                "Ganda": result["ganda"],
                "Foto Identitas": id_crop_path
            }

            for q_num in range(1, config["num_questions"] + 1):
                ans = result["jawaban_siswa"].get(q_num, "-")
                status = "V" if result["detail"].get(q_num, {}).get("status") else "X"
                row[f"No_{q_num:02d}"] = f"{ans} ({status})"

            rekap_data.append(row)
            print(f"SUKSES (Nilai: {result['score']:.1f})")

        except Exception as e:
            print(f"ERROR: {str(e)}")
            rekap_data.append({
                "No": idx,
                "Nama File": filename,
                "Nilai Akhir": 0,
                "Keterangan": f"Gagal diproses: {str(e)}"
            })

    df = pd.DataFrame(rekap_data)
    excel_path = os.path.join(output_folder, "REKAP_NILAI_UJIAN.xlsx")
    df.to_excel(excel_path, index=False)
    print(f"\n[SELESAI] Rekapitulasi nilai berhasil diekspor ke: {excel_path}")
    return excel_path


def process_batch_table_exam(
    input_folder,
    answer_key,
    total_questions=30,
    num_tables=2,
    num_options=5,
    output_folder="hasil_koreksi_tabel"
):
    """Memproses folder foto LJK untuk Format Tabel Bergaris (Tanpa 4-Marker, PG + Essay)."""
    os.makedirs(output_folder, exist_ok=True)
    crop_dir = os.path.join(output_folder, "identitas_siswa")
    essay_dir = os.path.join(output_folder, "uraian_essay")
    os.makedirs(crop_dir, exist_ok=True)
    os.makedirs(essay_dir, exist_ok=True)

    image_files = _collect_images(input_folder)

    if not image_files:
        print(f"[PERINGATAN] Tidak ditemukan gambar ujian di folder '{input_folder}'")
        return None

    print(f"[*] [Mode Tabel Bergaris] Ditemukan {len(image_files)} lembar ujian ({total_questions} soal PG). Memulai koreksi...")
    rekap_data = []

    for idx, img_path in enumerate(image_files, 1):
        filename = os.path.basename(img_path)
        base_name = os.path.splitext(filename)[0]
        print(f"[{idx}/{len(image_files)}] Memproses: {filename} ...", end=" ")

        try:
            image = cv2.imread(img_path)
            if image is None:
                print("GAGAL (File gambar rusak)")
                continue

            result = grade_table_exam(
                image,
                answer_key,
                total_questions=total_questions,
                num_tables=num_tables,
                num_options=num_options
            )

            annotated_path = os.path.join(output_folder, f"hasil_{base_name}.png")
            cv2.imwrite(annotated_path, result["annotated_image"])

            id_crop_path = os.path.join(crop_dir, f"identitas_{base_name}.png")
            cv2.imwrite(id_crop_path, result["identity_crop"])

            essay_crop_path = os.path.join(essay_dir, f"essay_{base_name}.png")
            cv2.imwrite(essay_crop_path, result["essay_crop"])

            row = {
                "No": idx,
                "Nama File": filename,
                "Nilai PG (0-100)": result["score"],
                "Benar": result["benar"],
                "Salah": result["salah"],
                "Kosong": result["kosong"],
                "Ganda": result["ganda"],
                "Foto Identitas": id_crop_path,
                "Foto Essay": essay_crop_path
            }

            for q_num in range(1, total_questions + 1):
                ans = result["jawaban_siswa"].get(q_num, "-")
                status = "V" if result["detail"].get(q_num, {}).get("status") else "X"
                row[f"No_{q_num:02d}"] = f"{ans} ({status})"

            rekap_data.append(row)
            print(f"SUKSES (Nilai PG: {result['score']:.1f})")

        except Exception as e:
            print(f"ERROR: {str(e)}")
            rekap_data.append({
                "No": idx,
                "Nama File": filename,
                "Nilai PG (0-100)": 0,
                "Keterangan": f"Gagal diproses: {str(e)}"
            })

    df = pd.DataFrame(rekap_data)
    excel_path = os.path.join(output_folder, "REKAP_NILAI_UJIAN_TABEL.xlsx")
    df.to_excel(excel_path, index=False)
    print(f"\n[SELESAI] Rekapitulasi nilai berhasil diekspor ke: {excel_path}")
    return excel_path
