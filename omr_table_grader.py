"""
Modul OMR Format Tabel Bergaris (Tanpa 4 Corner Marker)
Dirancang khusus untuk LJK konvensional berbentuk tabel grid seperti:
- Format 2 Tabel Pilihan Ganda (misal: Kiri No. 1-15, Kanan No. 16-30, total 30 soal)
- Mendukung jumlah soal per tabel yang fleksibel (misal 15, 20, atau 25 baris per tabel)
- Mendukung 5 opsi (A-E) maupun 4 opsi (A-D) dengan kolom 'NO' di sebelah kiri
- Mendukung tanda SILANG (X) pulpen/pensil
- Otomatis memotong (crop) area Biodata Siswa (di atas tabel) dan area Uraian/Essay (di bawah tabel)
"""

import cv2
import numpy as np
import os


def order_points(pts):
    """Mengurutkan 4 titik koordinat menjadi [TL, TR, BR, BL]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]   # Top-Left
    rect[2] = pts[np.argmax(s)]   # Bottom-Right

    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # Top-Right
    rect[3] = pts[np.argmax(diff)]  # Bottom-Left
    return rect


def get_quad_from_contour(cnt):
    """
    Mengekstrak 4 sudut paling presisi (TL, TR, BR, BL) dari kontur sebuah blok tabel
    dengan mencari titik ekstrim dari convex hull kontur.
    """
    hull = cv2.convexHull(cnt)
    pts = hull.reshape(-1, 2).astype("float32")
    return order_points(pts)


def find_table_blocks(image, expected_tables=2):
    """
    Mendeteksi blok-blok tabel pilihan ganda bergaris penuh pada foto LJK.
    Mengembalikan list berisi tuple (quad_pts, bounding_rect) terurut dari kiri ke kanan.
    """
    img_h, img_w = image.shape[:2]
    total_area = float(img_h * img_w)

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (3, 3), 0)

    # Binerisasi adaptif untuk menonjolkan garis tabel tipis sekalipun pencahayaan tidak rata
    block_size = max(15, int(min(img_h, img_w) * 0.025) | 1)
    thresh = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, 5
    )

    # Panjang kernel proporsional terhadap ukuran gambar
    h_len = max(18, int(img_w * 0.04))
    v_len = max(18, int(img_h * 0.025))

    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))

    h_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel, iterations=1)
    v_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_kernel, iterations=1)

    # Titik persimpangan garis horizontal & vertikal (ciri khas kuat sebuah tabel)
    intersections = cv2.bitwise_and(
        cv2.dilate(h_lines, np.ones((3, 3), np.uint8), iterations=1),
        cv2.dilate(v_lines, np.ones((3, 3), np.uint8), iterations=1)
    )

    # Gabungkan garis H dan V untuk membentuk kontur tabel utuh
    grid = cv2.add(h_lines, v_lines)
    close_k = max(3, int(min(img_h, img_w) * 0.006))
    grid = cv2.dilate(grid, np.ones((close_k, close_k), np.uint8), iterations=2)
    grid = cv2.morphologyEx(grid, cv2.MORPH_CLOSE, np.ones((close_k * 2, close_k * 2), np.uint8))

    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidates = []
    for c in cnts:
        area = cv2.contourArea(c)
        if area < total_area * 0.012 or area > total_area * 0.45:
            continue

        x, y, w, h = cv2.boundingRect(c)
        rect_area = float(w * h)
        fill_ratio = area / rect_area if rect_area > 0 else 0
        aspect = float(w) / float(h)

        # Tabel pilihan ganda berbentuk persegi / vertikal-persegi dengan fill_ratio tinggi
        if fill_ratio < 0.55 or not (0.35 <= aspect <= 2.5):
            continue

        # Hitung jumlah persimpangan garis di dalam bounding box (tabel punya banyak persimpangan)
        inter_roi = intersections[y:y + h, x:x + w]
        num_labels, _ = cv2.connectedComponents(inter_roi)
        num_intersections = num_labels - 1

        if num_intersections >= 15:
            quad = get_quad_from_contour(c)
            candidates.append({
                "quad": quad,
                "bbox": (x, y, w, h),
                "area": area,
                "intersections": num_intersections,
                "cx": x + w / 2.0,
                "cy": y + h / 2.0
            })

    if len(candidates) < expected_tables:
        raise ValueError(
            f"Gagal mendeteksi {expected_tables} tabel pilihan ganda. "
            f"Hanya ditemukan {len(candidates)} blok tabel. Pastikan foto LJK jelas, tidak terpotong, dan bergaris tabel."
        )

    # Pilih kandidat terbaik berdasarkan jumlah persimpangan garis tertinggi
    candidates.sort(key=lambda item: (item["intersections"], item["area"]), reverse=True)
    selected = candidates[:expected_tables]

    # Urutkan dari kiri ke kanan (Tabel 1 di kiri, Tabel 2 di kanan)
    selected.sort(key=lambda item: item["cx"])
    return selected


def warp_table(image, quad, target_w=540, target_h=640):
    """Meluruskan satu blok tabel ke ukuran standar target_w x target_h."""
    dst = np.array([
        [0, 0],
        [target_w - 1, 0],
        [target_w - 1, target_h - 1],
        [0, target_h - 1]
    ], dtype="float32")
    M = cv2.getPerspectiveTransform(quad, dst)
    warped = cv2.warpPerspective(image, M, (target_w, target_h), flags=cv2.INTER_CUBIC)
    return warped, M


def detect_grid_lines_1d(binary_lines, axis, expected_count, total_len):
    """
    Mendeteksi posisi garis grid internal (horizontal atau vertikal) dari proyeksi piksel.
    Jika garis tidak terdeteksi sempurna, fallback otomatis ke pembagian merata yang presisi.
    """
    # Proyeksi jumlah piksel putih sepanjang sumbu
    proj = np.sum(binary_lines > 0, axis=axis).astype("float32")
    if proj.max() == 0:
        return np.linspace(0, total_len - 1, expected_count + 1).astype(int).tolist()

    # Ambang batas garis: minimal 35% dari panjang/lebar penuh
    threshold = proj.max() * 0.35
    is_line = proj >= threshold

    # Kelompokkan indeks piksel yang berdekatan menjadi satu garis pusat
    positions = []
    in_seg = False
    seg_start = 0
    for i, val in enumerate(is_line):
        if val and not in_seg:
            in_seg = True
            seg_start = i
        elif not val and in_seg:
            in_seg = False
            positions.append((seg_start + i - 1) / 2.0)
    if in_seg:
        positions.append((seg_start + len(is_line) - 1) / 2.0)

    # Filter garis yang terlalu berdekatan (< 45% ukuran sel teoritis)
    expected_step = total_len / float(expected_count)
    merged = []
    for p in positions:
        if not merged or (p - merged[-1]) >= expected_step * 0.45:
            merged.append(p)
        else:
            merged[-1] = (merged[-1] + p) / 2.0

    # Pastikan titik awal (0) dan akhir (total_len - 1) ada
    if not merged or merged[0] > expected_step * 0.4:
        merged.insert(0, 0.0)
    if merged[-1] < total_len - 1 - expected_step * 0.4:
        merged.append(float(total_len - 1))

    # Jika jumlah garis persis sesuai expected_count + 1, gunakan langsung!
    if len(merged) == expected_count + 1:
        return [int(round(p)) for p in merged]

    # Jika kurang/lebih sedikit, gunakan interpolasi linear yang terikat ke batas terluar tabel
    start_pos = merged[0]
    end_pos = merged[-1]
    return np.linspace(start_pos, end_pos, expected_count + 1).astype(int).tolist()


def grade_table_exam(
    image,
    answer_key,
    total_questions=30,
    num_tables=2,
    num_options=5,
    has_header_row=True,
    has_no_col=True,
    threshold_cross=0.14,
    points_per_question=None,
    sensitivity="high"
):
    """
    Mengoreksi LJK Format Tabel Bergaris (seperti format SAS/PAS 2 kolom PG + Essay)
    TANPA memerlukan 4 titik sudut hitam (corner markers).

    Parameter:
    - image: Citra BGR OpenCV dari foto/scan LJK
    - answer_key: dict {1: 'E', 2: 'B', ...}
    - total_questions: total soal PG (default 30)
    - num_tables: jumlah blok tabel PG (default 2: Kiri & Kanan)
    - num_options: jumlah opsi jawaban (5 = A-E, 4 = A-D)
    - has_header_row: True jika baris paling atas tabel adalah header 'NO | A | B | C | D | E'
    - has_no_col: True jika kolom paling kiri tabel adalah kolom nomor soal 'NO'
    - threshold_cross: ambang rasio piksel untuk mendeteksi tanda silang (X)
    """
    options = ["A", "B", "C", "D", "E"][:num_options]
    rows_per_table = int(np.ceil(total_questions / float(num_tables)))
    total_grid_rows = rows_per_table + (1 if has_header_row else 0)
    total_grid_cols = num_options + (1 if has_no_col else 0)

    # Perkecil foto beresolusi sangat besar (misal kamera HP 12MP) agar super cepat & hemat RAM di cloud (Render 512MB)
    max_dim = 1400
    ih, iw = image.shape[:2]
    if max(ih, iw) > max_dim:
        scale = max_dim / float(max(ih, iw))
        image = cv2.resize(image, (int(iw * scale), int(ih * scale)), interpolation=cv2.INTER_AREA)

    # Normalisasi kontras otomatis pada grayscale (hemat RAM 12x dibanding float32 3-channel)
    g0 = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    p2, p98 = np.percentile(g0, (2, 98))
    if (p98 - p2) > 5.0:
        g_norm = np.clip((g0.astype("float32") - p2) * (255.0 / float(p98 - p2)), 0, 255).astype("uint8")
    else:
        g_norm = g0
    proc_image = cv2.cvtColor(g_norm, cv2.COLOR_GRAY2BGR)

    # 1. Temukan blok-blok tabel pilihan ganda pada citra yang sudah dinormalisasi
    table_blocks = find_table_blocks(proc_image, expected_tables=num_tables)

    annotated = image.copy()
    student_answers = {}
    detailed_scores = {}

    num_correct = 0
    num_incorrect = 0
    num_blank = 0
    num_invalid = 0

    target_w = 540
    target_h = max(480, total_grid_rows * 40)

    q_num = 1
    for t_idx, block in enumerate(table_blocks):
        quad = block["quad"]
        warped_table, M = warp_table(proc_image, quad, target_w=target_w, target_h=target_h)
        M_inv = np.linalg.inv(M)

        gray_t = cv2.cvtColor(warped_table, cv2.COLOR_BGR2GRAY)
        blur_t = cv2.GaussianBlur(gray_t, (3, 3), 0)

        # Threshold adaptif untuk memisahkan garis tabel
        thresh_t = cv2.adaptiveThreshold(
            blur_t, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 19, 8
        )

        # Ekstrak garis horizontal & vertikal di dalam tabel yang sudah diluruskan
        h_k = cv2.getStructuringElement(cv2.MORPH_RECT, (target_w // 6, 1))
        v_k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, target_h // 6))
        h_lines_t = cv2.morphologyEx(thresh_t, cv2.MORPH_OPEN, h_k)
        v_lines_t = cv2.morphologyEx(thresh_t, cv2.MORPH_OPEN, v_k)

        y_lines = detect_grid_lines_1d(h_lines_t, axis=1, expected_count=total_grid_rows, total_len=target_h)
        x_lines = detect_grid_lines_1d(v_lines_t, axis=0, expected_count=total_grid_cols, total_len=target_w)

        # Estimasi warna kertas lokal dengan median blur besar (kebal bayangan & foto redup)
        bg = cv2.medianBlur(gray_t, 31).astype("float32")
        diff_dark = np.clip(bg - gray_t.astype("float32"), 0.0, 255.0)

        # Atur ambang sensitivitas deteksi coretan tipis
        if sensitivity == "high":
            dark_cutoff = 35.0
            min_top_score = 3.5
            min_ratio_med = 1.28
            min_delta_med = 1.5
        elif sensitivity == "strict":
            dark_cutoff = 50.0
            min_top_score = 7.0
            min_ratio_med = 1.50
            min_delta_med = 3.5
        else:  # normal
            dark_cutoff = 42.0
            min_top_score = 5.0
            min_ratio_med = 1.38
            min_delta_med = 2.5

        # Pembobotan non-linear pada piksel tinta di atas cutoff
        excess_ink = np.maximum(diff_dark - dark_cutoff, 0.0) ** 1.5

        start_row = 1 if has_header_row else 0
        start_col = 1 if has_no_col else 0

        for r in range(start_row, total_grid_rows):
            if q_num > total_questions:
                break

            y1, y2 = y_lines[r], y_lines[r + 1]
            cell_h = y2 - y1
            pad_y = max(4, int(cell_h * 0.22))

            fill_ratios = {}
            cell_boxes = {}

            for opt_i, opt in enumerate(options):
                c_idx = start_col + opt_i
                x1, x2 = x_lines[c_idx], x_lines[c_idx + 1]
                cell_w = x2 - x1
                pad_x = max(6, int(cell_w * 0.25))

                roi_ink = excess_ink[y1 + pad_y: y2 - pad_y, x1 + pad_x: x2 - pad_x]
                if roi_ink.size > 0:
                    fill_ratios[opt] = float(np.mean(roi_ink))
                else:
                    fill_ratios[opt] = 0.0

                cell_boxes[opt] = (x1, y1, x2, y2)

            # Analisis distribusi skor kegelapan dalam 1 baris
            ratios_vals = list(fill_ratios.values())
            median_score = float(np.median(ratios_vals))

            sorted_opts = sorted(fill_ratios.items(), key=lambda item: item[1], reverse=True)
            top_opt, top_score = sorted_opts[0]
            second_opt, second_score = sorted_opts[1]

            ratio_to_med = top_score / max(median_score, 1.0)
            second_ratio_to_med = second_score / max(median_score, 1.0)

            # Deteksi coretan (termasuk coretan sangat tipis yang menonjol di atas 4 kotak kosong lainnya)
            is_marked = (
                top_score >= min_top_score
                and ratio_to_med >= min_ratio_med
                and (top_score - median_score) >= min_delta_med
            )

            if is_marked:
                # Cek jawaban ganda (hanya jika 2 kotak sama-sama disilang kuat & hampir setara)
                if (
                    second_score >= max(min_top_score * 2.2, 8.0)
                    and second_ratio_to_med >= 1.75
                    and second_score >= top_score * 0.85
                ):
                    detected_ans = "DOUBLE"
                else:
                    detected_ans = top_opt
            else:
                detected_ans = "KOSONG"

            student_answers[q_num] = detected_ans

            # Pencocokan dengan kunci jawaban & menggambar anotasi balik ke foto asli
            correct_ans = answer_key.get(q_num)
            is_correct = False

            def draw_cell_on_original(opt_label, color_bgr, thickness=2):
                if opt_label not in cell_boxes:
                    return
                cx1, cy1, cx2, cy2 = cell_boxes[opt_label]
                pts_src = np.array([[[cx1, cy1], [cx2, cy1], [cx2, cy2], [cx1, cy2]]], dtype="float32")
                pts_orig = cv2.perspectiveTransform(pts_src, M_inv)[0].astype(np.int32)
                cv2.polylines(annotated, [pts_orig], isClosed=True, color=color_bgr, thickness=thickness)

            if correct_ans:
                if detected_ans == correct_ans:
                    is_correct = True
                    num_correct += 1
                    draw_cell_on_original(detected_ans, (0, 200, 0), 2)
                elif detected_ans in ["KOSONG", "DOUBLE"]:
                    if detected_ans == "KOSONG":
                        num_blank += 1
                    else:
                        num_invalid += 1
                    draw_cell_on_original(correct_ans, (0, 165, 255), 2)
                else:
                    num_incorrect += 1
                    draw_cell_on_original(detected_ans, (0, 0, 230), 2)
                    draw_cell_on_original(correct_ans, (0, 200, 0), 2)
            else:
                if detected_ans in options:
                    draw_cell_on_original(detected_ans, (255, 160, 0), 2)

            detailed_scores[q_num] = {
                "jawaban_siswa": detected_ans,
                "kunci": correct_ans,
                "status": is_correct,
                "ratios": {k: round(v, 3) for k, v in fill_ratios.items()}
            }
            q_num += 1

    # 2. Crop Otomatis Area Biodata Siswa (tepat di atas kedua tabel PG)
    img_h, img_w = image.shape[:2]
    min_x = min(b["bbox"][0] for b in table_blocks)
    max_x = max(b["bbox"][0] + b["bbox"][2] for b in table_blocks)
    min_y = min(b["bbox"][1] for b in table_blocks)
    max_y = max(b["bbox"][1] + b["bbox"][3] for b in table_blocks)

    table_h_avg = np.mean([b["bbox"][3] for b in table_blocks])
    bio_y1 = max(0, int(min_y - table_h_avg * 0.42))
    bio_y2 = max(bio_y1 + 10, int(min_y - 4))
    bio_x1 = max(0, int(min_x - 15))
    bio_x2 = min(img_w, int(max_x + 15))
    identity_crop = image[bio_y1:bio_y2, bio_x1:bio_x2].copy()

    # 3. Crop Otomatis Area Uraian/Essay (di bawah kedua tabel PG)
    essay_y1 = min(img_h - 10, int(max_y + 8))
    essay_y2 = min(img_h, int(max_y + table_h_avg * 2.2))
    essay_crop = image[essay_y1:essay_y2, bio_x1:bio_x2].copy()

    # 4. Hitung Skor Akhir Pilihan Ganda
    if points_per_question is not None and points_per_question > 0:
        score = num_correct * float(points_per_question)
        max_score = total_questions * float(points_per_question)
        score_label = f"{score:.1f}/{max_score:g}"
    else:
        score = (num_correct / float(total_questions)) * 100.0 if total_questions > 0 else 0.0
        score_label = f"{score:.1f}"

    # Banner Skor pada Gambar Anotasi
    banner_h = max(36, int(img_h * 0.045))
    font_scale = max(0.55, img_w / 950.0)
    cv2.rectangle(annotated, (10, 10), (min(img_w - 10, int(img_w * 0.94)), 10 + banner_h), (255, 255, 255), -1)
    cv2.rectangle(annotated, (10, 10), (min(img_w - 10, int(img_w * 0.94)), 10 + banner_h), (0, 0, 180), 2)
    score_banner = f"PG SKOR: {score_label} | B:{num_correct} S:{num_incorrect} K:{num_blank}"
    cv2.putText(annotated, score_banner, (18, 10 + int(banner_h * 0.72)), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 0, 180), 2)

    return {
        "score": round(score, 2),
        "total_soal": total_questions,
        "benar": num_correct,
        "salah": num_incorrect,
        "kosong": num_blank,
        "ganda": num_invalid,
        "jawaban_siswa": student_answers,
        "detail": detailed_scores,
        "identity_crop": identity_crop,
        "essay_crop": essay_crop,
        "annotated_image": annotated
    }
