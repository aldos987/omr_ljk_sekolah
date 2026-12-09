"""
Modul Inti OMR Grader untuk Membaca LJK Berbasis OpenCV
- Deteksi 4 Corner Marker hitam solid
- Melakukan Perspective Transform (meluruskan kertas yang miring secara presisi)
- Deteksi Tanda Silang (X) pada opsi A, B, C, D, E
- Penilaian otomatis berdasarkan Kunci Jawaban
- Crop area identitas (nama/kelas) siswa untuk arsip visual
- Pembuatan gambar anotasi koreksi (hijau = benar, merah = salah)
"""

import cv2
import numpy as np
import json
import os

def load_template_config(config_path):
    """Membaca file konfigurasi koordinat LJK hasil generate_ljk.py."""
    with open(config_path, "r") as f:
        return json.load(f)

def order_points(pts):
    """
    Mengurutkan 4 titik koordinat menjadi:
    [Top-Left, Top-Right, Bottom-Right, Bottom-Left]
    """
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]   # Top-Left (jumlah x+y terkecil)
    rect[2] = pts[np.argmax(s)]   # Bottom-Right (jumlah x+y terbesar)

    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # Top-Right
    rect[3] = pts[np.argmax(diff)]  # Bottom-Left
    return rect

def find_corner_markers(image):
    """
    Mendeteksi 4 kotak hitam solid (corner markers) di pojok-pojok lembar ujian.
    Mengembalikan 4 titik pusat marker dalam urutan [TL, TR, BR, BL].
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    
    thresh_val, _ = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    cutoff = max(50, min(int(thresh_val * 0.85), 140))
    _, thresh_inv = cv2.threshold(blurred, cutoff, 255, cv2.THRESH_BINARY_INV)
    
    contours, _ = cv2.findContours(thresh_inv, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    
    img_h, img_w = image.shape[:2]
    total_area = img_w * img_h
    
    candidates = []
    
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < (total_area * 0.0003) or area > (total_area * 0.02):
            continue
            
        x, y, w, h = cv2.boundingRect(cnt)
        aspect = float(w) / h
        
        if 0.70 <= aspect <= 1.40:
            roi = thresh_inv[y:y+h, x:x+w]
            density = cv2.countNonZero(roi) / float(w * h)
            
            if density >= 0.75:
                cX = float(x + w / 2.0)
                cY = float(y + h / 2.0)
                candidates.append((cX, cY, area))
                
    if len(candidates) < 4:
        raise ValueError(f"Gagal mendeteksi 4 corner marker. Hanya ditemukan {len(candidates)} kandidat kotak.")
        
    pts_array = np.array([[c[0], c[1]] for c in candidates], dtype="float32")
    
    if len(candidates) == 4:
        return order_points(pts_array)
        
    mid_x, mid_y = img_w / 2.0, img_h / 2.0
    tl, tr, br, bl = None, None, None, None
    d_tl, d_tr, d_br, d_bl = float("inf"), float("inf"), float("inf"), float("inf")
    
    for p in pts_array:
        x, y = p
        if x < mid_x and y < mid_y:
            d = x**2 + y**2
            if d < d_tl: d_tl = d; tl = p
        elif x >= mid_x and y < mid_y:
            d = (img_w - x)**2 + y**2
            if d < d_tr: d_tr = d; tr = p
        elif x >= mid_x and y >= mid_y:
            d = (img_w - x)**2 + (img_h - y)**2
            if d < d_br: d_br = d; br = p
        else:
            d = x**2 + (img_h - y)**2
            if d < d_bl: d_bl = d; bl = p
            
    if tl is None or tr is None or br is None or bl is None:
        raise ValueError("Gagal menemukan 4 marker di keempat pojok kertas.")
        
    return np.array([tl, tr, br, bl], dtype="float32")

def calibrate_and_warp(image, detected_marker_pts, config, target_width=1240, target_height=None):
    """
    Melakukan Perspective Transform dengan mengalibrasikan pusat 4 marker
    terhadap posisi teoritisnya di template konfigurasi (mendukung A4 maupun F4).
    """
    rect_src = order_points(detected_marker_pts)
    
    pw = config["page_width"]
    ph = config["page_height"]
    msize = config["marker_size"]
    
    # Otomatis sesuaikan proporsi tinggi berdasarkan rasio ukuran kertas (A4 atau F4)
    target_height = int(round(target_width * (ph / float(pw))))
    
    scale_x = target_width / pw
    scale_y = target_height / ph
    
    m_tl = config["markers"]["TL"]
    m_tr = config["markers"]["TR"]
    m_br = config["markers"]["BR"]
    m_bl = config["markers"]["BL"]
    
    tl_center_pt = (m_tl[0] + msize/2.0, m_tl[1] + msize/2.0)
    tr_center_pt = (m_tr[0] + msize/2.0, m_tr[1] + msize/2.0)
    br_center_pt = (m_br[0] + msize/2.0, m_br[1] + msize/2.0)
    bl_center_pt = (m_bl[0] + msize/2.0, m_bl[1] + msize/2.0)
    
    dst_tl = [tl_center_pt[0] * scale_x, (ph - tl_center_pt[1]) * scale_y]
    dst_tr = [tr_center_pt[0] * scale_x, (ph - tr_center_pt[1]) * scale_y]
    dst_br = [br_center_pt[0] * scale_x, (ph - br_center_pt[1]) * scale_y]
    dst_bl = [bl_center_pt[0] * scale_x, (ph - bl_center_pt[1]) * scale_y]
    
    rect_dst = np.array([dst_tl, dst_tr, dst_br, dst_bl], dtype="float32")
    
    M = cv2.getPerspectiveTransform(rect_src, rect_dst)
    warped = cv2.warpPerspective(image, M, (target_width, target_height), flags=cv2.INTER_LANCZOS4)
    return warped

def pt_to_pixel(x_pt, y_pt, w_pt, h_pt, config_w, config_h, img_w, img_h):
    """
    Konversi koordinat ReportLab (origin di kiri-bawah) 
    ke koordinat piksel OpenCV (origin di kiri-atas).
    """
    x_px = int((x_pt / config_w) * img_w)
    y_px = int(((config_h - y_pt - h_pt) / config_h) * img_h)
    w_px = int((w_pt / config_w) * img_w)
    h_px = int((h_pt / config_h) * img_h)
    return x_px, y_px, w_px, h_px

def grade_exam(warped_img, config, answer_key, threshold_cross=0.18, points_per_question=None):
    """
    Memeriksa jawaban siswa dari gambar LJK yang sudah terkalibrasi presisi.
    """
    img_h, img_w = warped_img.shape[:2]
    config_w = config["page_width"]
    config_h = config["page_height"]
    
    gray = cv2.cvtColor(warped_img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    
    annotated = warped_img.copy()
    student_answers = {}
    detailed_scores = {}
    
    total_questions = config["num_questions"]
    num_correct = 0
    num_incorrect = 0
    num_blank = 0
    num_invalid = 0
    
    questions_cfg = config["questions"]
    
    for q_str, opts_cfg in questions_cfg.items():
        q_num = int(q_str)
        fill_ratios = {}
        box_coords = {}
        
        for opt, opt_info in opts_cfg.items():
            bx, by, bw, bh = pt_to_pixel(
                opt_info["x"], opt_info["y"], opt_info["w"], opt_info["h"],
                config_w, config_h, img_w, img_h
            )
            
            box_coords[opt] = (bx, by, bw, bh)
            
            pad_x = max(1, int(bw * 0.15))
            pad_y = max(1, int(bh * 0.15))
            
            roi = thresh[by + pad_y : by + bh - pad_y, bx + pad_x : bx + bw - pad_x]
            roi_pixels = roi.shape[0] * roi.shape[1]
            
            if roi_pixels > 0:
                filled = cv2.countNonZero(roi)
                fill_ratios[opt] = filled / float(roi_pixels)
            else:
                fill_ratios[opt] = 0.0
                
        sorted_opts = sorted(fill_ratios.items(), key=lambda item: item[1], reverse=True)
        top_opt, top_ratio = sorted_opts[0]
        second_opt, second_ratio = sorted_opts[1]
        
        detected_ans = None
        if top_ratio >= threshold_cross:
            if second_ratio >= (threshold_cross * 0.85) and (top_ratio - second_ratio) < 0.06:
                detected_ans = "DOUBLE"
            else:
                detected_ans = top_opt
        else:
            detected_ans = "KOSONG"
            
        student_answers[q_num] = detected_ans
        
        correct_ans = answer_key.get(q_num)
        is_correct = False
        
        if correct_ans:
            if detected_ans == correct_ans:
                is_correct = True
                num_correct += 1
                bx, by, bw, bh = box_coords[detected_ans]
                cv2.rectangle(annotated, (bx - 1, by - 1), (bx + bw + 1, by + bh + 1), (0, 180, 0), 2)
            elif detected_ans in ["KOSONG", "DOUBLE"]:
                if detected_ans == "KOSONG": num_blank += 1
                else: num_invalid += 1
                if correct_ans in box_coords:
                    cx, cy, cw, ch = box_coords[correct_ans]
                    cv2.rectangle(annotated, (cx - 1, cy - 1), (cx + cw + 1, cy + ch + 1), (255, 140, 0), 2)
            else:
                num_incorrect += 1
                bx, by, bw, bh = box_coords[detected_ans]
                cv2.rectangle(annotated, (bx - 1, by - 1), (bx + bw + 1, by + bh + 1), (0, 0, 220), 2)
                if correct_ans in box_coords:
                    cx, cy, cw, ch = box_coords[correct_ans]
                    cv2.rectangle(annotated, (cx - 1, cy - 1), (cx + cw + 1, cy + ch + 1), (0, 180, 0), 2)
                    
        detailed_scores[q_num] = {
            "jawaban_siswa": detected_ans,
            "kunci": correct_ans,
            "status": is_correct
        }
        
    id_box_pt = config["identity_box"]
    ix, iy, iw, ih = pt_to_pixel(
        id_box_pt[0], id_box_pt[1], id_box_pt[2], id_box_pt[3],
        config_w, config_h, img_w, img_h
    )
    identity_crop = warped_img[iy:iy+ih, ix:ix+iw].copy()
    
    if points_per_question is not None and points_per_question > 0:
        score = num_correct * float(points_per_question)
        max_score = total_questions * float(points_per_question)
        score_label = f"{score:.1f}/{max_score:g}"
    else:
        score = (num_correct / float(total_questions)) * 100.0 if total_questions > 0 else 0.0
        score_label = f"{score:.1f}"
    
    cv2.rectangle(annotated, (15, 15), (780, 65), (255, 255, 255), -1)
    cv2.rectangle(annotated, (15, 15), (780, 65), (0, 0, 150), 2)
    score_banner = f"NILAI: {score_label} | B:{num_correct} S:{num_incorrect} K:{num_blank} G:{num_invalid}"
    cv2.putText(annotated, score_banner, (25, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (0, 0, 180), 2)
    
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
        "annotated_image": annotated
    }
