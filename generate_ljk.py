"""
Script Generator Template LJK A4 & F4 (Folio) - Full Kustomisasi Kop, Logo & Isi LJK
- Mendukung ukuran kertas A4 (210 x 297 mm) dan F4 / Folio (215 x 330 mm)
- Mendukung kustomisasi penuh via Web UI:
  * Ganti Logo Kiri & Logo Kanan (Upload PNG/JPG)
  * Edit seluruh teks Kop Surat (Yayasan, Nama Sekolah, SK, Alamat, Kontak, Akreditasi, Email)
  * Edit Judul Ujian, Tahun Pelajaran, Semester, Tingkat/Kurikulum
  * Edit Label Biodata Siswa (5 baris) & Teks Petunjuk Pengisian
  * Pilihan Jumlah Opsi Jawaban (5 Opsi: A-B-C-D-E atau 4 Opsi: A-B-C-D)
"""

import os
import json
import argparse
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas

F4 = (215 * mm, 330 * mm)  # 609.45 x 935.43 pt (Standar Kertas HVS F4/Folio Indonesia)

PAPER_SIZES = {
    "A4": A4,
    "F4": F4
}

MARKER_SIZE = 18.0      # ~6.35 mm (persegi hitam solid)
MARGIN_X = 18.0         # ~6.35 mm dari tepi kiri/kanan kertas
MARGIN_Y = 18.0         # ~6.35 mm dari tepi atas/bawah kertas
CONTENT_MARGIN_X = 36.0 # Batas kiri/kanan konten utama

DEFAULT_SETTINGS = {
    "nama_yayasan": "YAYASAN PENDIDIKAN SEKOLAH PENDOPO",
    "singkatan_yayasan": "( YPSP )",
    "sk_menkumham": "SK.MENKUMHAM RI NOMOR: AHU-0021181.AH.01.04 Tahun 2023",
    "nama_sekolah": "SMA YKPP PENDOPO",
    "alamat_sekolah": "Jln. Cemara No.18p Komperta Pendopo Kabupaten Pali",
    "kontak_sekolah": "Telp. (0713) 390055 Ext. 4346. Kode Pos.31211",
    "akreditasi": "STATUS AKREDITASI: A (SANGAT BAIK)",
    "email": "smaykpp18p@gmail.com",
    "judul_asesmen": "PENILAIAN AKHIR SEMESTER (PAS)",
    "tahun_pelajaran": "2026/2027",
    "semester": "GANJIL",
    "keterangan_kelas": "KELAS X, XI, XII (KURIKULUM MERDEKA)",
    "ukuran_kertas": "A4",
    "jumlah_opsi": 5,
    "tampilkan_logo_kiri": True,
    "tampilkan_logo_kanan": True,
    "logo_kiri_file": "logo_sumsel_clean.png",
    "logo_kanan_file": "logo_ykpp_clean.png",
    "label_biodata_1": "NAMA LENGKAP",
    "label_biodata_2": "NISN / NO. PESERTA",
    "label_biodata_3": "KELAS / RUANG",
    "label_biodata_4": "MATA PELAJARAN",
    "label_biodata_5": "HARI / TANGGAL",
    "petunjuk_baris_1": "1. Beri tanda SILANG ( X ) dengan pulpen hitam/biru tepat di dalam kotak huruf.",
    "petunjuk_baris_2": "2. Coretan harus jelas & tegas. Jika salah: coret dua garis ( = ), lalu silang kotak baru."
}

def get_markers(page_w, page_h):
    """Menghitung koordinat 4 corner marker sesuai ukuran kertas (A4 atau F4)."""
    return {
        "TL": (MARGIN_X, page_h - MARGIN_Y - MARKER_SIZE),
        "TR": (page_w - MARGIN_X - MARKER_SIZE, page_h - MARGIN_Y - MARKER_SIZE),
        "BL": (MARGIN_X, MARGIN_Y),
        "BR": (page_w - MARGIN_X - MARKER_SIZE, MARGIN_Y)
    }

def load_settings(custom_path=None):
    """Membaca pengaturan teks & kustomisasi LJK dari file JSON."""
    settings = DEFAULT_SETTINGS.copy()
    script_dir = os.path.dirname(os.path.abspath(__file__))
    json_path = custom_path if custom_path else os.path.join(script_dir, "pengaturan_ljk.json")
    
    if os.path.exists(json_path):
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                user_settings = json.load(f)
                settings.update(user_settings)
        except Exception as e:
            print(f"[PERINGATAN] Gagal membaca {json_path}: {e}")
            
    return settings

def draw_corner_markers(c, markers):
    """Menggambar 4 kotak jangkar hitam solid di pojok kertas."""
    c.setFillColor(colors.black)
    c.setStrokeColor(colors.black)
    for pos, (x, y) in markers.items():
        c.rect(x, y, MARKER_SIZE, MARKER_SIZE, fill=1, stroke=0)

def draw_official_kop(c, script_dir, page_w, page_h, settings=None):
    """
    Menggambar Kop Surat Resmi yang dapat dikustomisasi sepenuhnya (Teks & Logo Kiri/Kanan).
    """
    if settings is None:
        settings = load_settings()
        
    kop_top_y = page_h - MARGIN_Y - 12
    center_x = page_w / 2.0
    
    logo_kiri_name = settings.get("logo_kiri_file", "logo_sumsel_clean.png")
    logo_kanan_name = settings.get("logo_kanan_file", "logo_ykpp_clean.png")
    
    logo_sumsel = os.path.join(script_dir, logo_kiri_name)
    logo_ykpp = os.path.join(script_dir, logo_kanan_name)
    
    logo_w = 38
    logo_h = 55
    logo_y = kop_top_y - 62
    logo_offset_x = MARGIN_X + MARKER_SIZE + 24
    
    # 1. Logo Kiri
    if settings.get("tampilkan_logo_kiri", True) and os.path.exists(logo_sumsel):
        try:
            c.drawImage(logo_sumsel, logo_offset_x, logo_y, width=logo_w, height=logo_h, preserveAspectRatio=True, mask='auto')
        except Exception as e:
            print(f"[WARN] Gagal memuat logo kiri: {e}")
        
    # 2. Logo Kanan
    if settings.get("tampilkan_logo_kanan", True) and os.path.exists(logo_ykpp):
        try:
            c.drawImage(logo_ykpp, page_w - logo_offset_x - logo_w, logo_y, width=logo_w, height=logo_h, preserveAspectRatio=True, mask='auto')
        except Exception as e:
            print(f"[WARN] Gagal memuat logo kanan: {e}")
        
    # 3. Teks Kop Surat
    c.setFillColor(colors.black)
    
    c.setFont("Helvetica-Bold", 10.0)
    c.drawCentredString(center_x, kop_top_y - 8, settings.get("nama_yayasan", ""))
    
    c.setFont("Helvetica-Bold", 9.0)
    c.drawCentredString(center_x, kop_top_y - 18, settings.get("singkatan_yayasan", ""))
    
    c.setFont("Helvetica", 6.8)
    c.drawCentredString(center_x, kop_top_y - 27, settings.get("sk_menkumham", ""))
    
    c.setFont("Helvetica-Bold", 13.5)
    c.drawCentredString(center_x, kop_top_y - 41, settings.get("nama_sekolah", ""))
    
    c.setFont("Helvetica", 7.0)
    c.drawCentredString(center_x, kop_top_y - 51, settings.get("alamat_sekolah", ""))
    
    c.setFont("Helvetica", 7.0)
    c.drawCentredString(center_x, kop_top_y - 59, settings.get("kontak_sekolah", ""))
    
    c.setFont("Helvetica-Bold", 7.0)
    akreditasi = settings.get("akreditasi", "").strip()
    email = settings.get("email", "").strip()
    if akreditasi and email:
        bottom_kop_line = f"{akreditasi}  *  Email: {email}"
    elif akreditasi:
        bottom_kop_line = akreditasi
    elif email:
        bottom_kop_line = f"Email: {email}"
    else:
        bottom_kop_line = ""
    c.drawCentredString(center_x, kop_top_y - 68, bottom_kop_line)
    
    # 4. Garis Pembatas Kop Resmi (Garis Ganda)
    line_y = kop_top_y - 74
    c.setStrokeColor(colors.black)
    c.setLineWidth(1.6)
    c.line(CONTENT_MARGIN_X, line_y, page_w - CONTENT_MARGIN_X, line_y)
    c.setLineWidth(0.6)
    c.line(CONTENT_MARGIN_X, line_y - 2.5, page_w - CONTENT_MARGIN_X, line_y - 2.5)
    
    # 5. Judul Asesmen
    judul = settings.get("judul_asesmen", "PENILAIAN AKHIR SEMESTER")
    c.setFont("Helvetica-Bold", 9.5)
    c.drawCentredString(center_x, line_y - 14, f"LEMBAR JAWABAN KOMPUTER (LJK) - {judul.upper()}")
    
    th_pel = settings.get("tahun_pelajaran", "2026/2027")
    smtr = settings.get("semester", "")
    smtr_str = f" SEMESTER {smtr.upper()}" if smtr else ""
    kls = settings.get("keterangan_kelas", "KELAS X, XI, XII (KURIKULUM MERDEKA)")
    
    c.setFont("Helvetica", 7.5)
    c.setFillColor(colors.HexColor("#424242"))
    c.drawCentredString(center_x, line_y - 24, f"TAHUN PELAJARAN {th_pel}{smtr_str}  *  {kls}")
    
    return line_y - 28

def draw_student_identity_box(c, top_y, page_w, is_f4=False, settings=None):
    """Menggambar Kotak Isian Identitas Siswa dengan label yang dapat disesuaikan."""
    if settings is None:
        settings = DEFAULT_SETTINGS
        
    box_x = CONTENT_MARGIN_X
    box_w = page_w - 2 * box_x
    box_h = 80 if is_f4 else 72
    box_y = top_y - box_h - (8 if is_f4 else 4)
    
    c.setStrokeColor(colors.HexColor("#424242"))
    c.setLineWidth(0.9)
    c.roundRect(box_x, box_y, box_w, box_h, radius=3, fill=0, stroke=1)
    
    col1_w = box_w * 0.58
    col2_w = box_w * 0.22
    div1_x = box_x + col1_w
    div2_x = div1_x + col2_w
    
    c.setLineWidth(0.5)
    c.setStrokeColor(colors.HexColor("#888888"))
    c.line(div1_x, box_y, div1_x, box_y + box_h)
    c.line(div2_x, box_y, div2_x, box_y + box_h)
    
    c.setFont("Helvetica-Bold", 7.8)
    c.setFillColor(colors.black)
    
    row_gap = 15.0 if is_f4 else 13.5
    start_r = box_y + box_h - (15 if is_f4 else 14)
    
    labels = [
        (settings.get("label_biodata_1", "NAMA LENGKAP"), ":", start_r),
        (settings.get("label_biodata_2", "NISN / NO. PESERTA"), ":", start_r - row_gap),
        (settings.get("label_biodata_3", "KELAS / RUANG"), ":", start_r - 2 * row_gap),
        (settings.get("label_biodata_4", "MATA PELAJARAN"), ":", start_r - 3 * row_gap),
        (settings.get("label_biodata_5", "HARI / TANGGAL"), ":", start_r - 4 * row_gap)
    ]
    
    label_w = 104
    for lbl, colon, ry in labels:
        c.drawString(box_x + 8, ry, str(lbl).upper()[:22])
        c.drawString(box_x + label_w, ry, colon)
        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.setLineWidth(0.5)
        c.line(box_x + label_w + 8, ry - 1.5, div1_x - 10, ry - 1.5)
        
    # Tanda Tangan Siswa
    c.setFont("Helvetica-Bold", 7.5)
    c.setFillColor(colors.HexColor("#212121"))
    c.drawCentredString(div1_x + (col2_w / 2.0), box_y + box_h - 13, "TANDA TANGAN SISWA")
    c.setStrokeColor(colors.HexColor("#CCCCCC"))
    c.rect(div1_x + 8, box_y + 8, col2_w - 16, box_h - 25, fill=0, stroke=1)
    
    # Nilai Guru
    c.setFont("Helvetica-Bold", 7.5)
    c.setFillColor(colors.HexColor("#212121"))
    col3_w = box_w - col1_w - col2_w
    c.drawCentredString(div2_x + (col3_w / 2.0), box_y + box_h - 13, "NILAI / SKOR GURU")
    c.setStrokeColor(colors.HexColor("#CCCCCC"))
    c.rect(div2_x + 8, box_y + 8, col3_w - 16, box_h - 25, fill=0, stroke=1)
    
    return {
        "identity_box": [box_x, box_y, box_w, box_h],
        "bottom_y": box_y
    }

def draw_instruction_box(c, top_y, page_w, is_f4=False, settings=None):
    """Menggambar Kotak Petunjuk Pengisian dengan kalimat yang dapat disesuaikan."""
    if settings is None:
        settings = DEFAULT_SETTINGS
        
    box_x = CONTENT_MARGIN_X
    box_w = page_w - 2 * box_x
    box_h = 42 if is_f4 else 38
    box_y = top_y - box_h - (8 if is_f4 else 6)
    
    c.setFillColor(colors.HexColor("#F8F9FA"))
    c.setStrokeColor(colors.HexColor("#9E9E9E"))
    c.setLineWidth(0.8)
    c.roundRect(box_x, box_y, box_w, box_h, radius=3, fill=1, stroke=1)
    
    left_w = box_w * 0.72
    right_x = box_x + left_w
    
    c.setStrokeColor(colors.HexColor("#E0E0E0"))
    c.setLineWidth(0.6)
    c.line(right_x, box_y + 3, right_x, box_y + box_h - 3)
    
    c.setFont("Helvetica-Bold", 7.8)
    c.setFillColor(colors.HexColor("#D32F2F"))
    c.drawString(box_x + 8, box_y + box_h - 12, "PETUNJUK PENGISIAN:")
    
    p1 = settings.get("petunjuk_baris_1", DEFAULT_SETTINGS["petunjuk_baris_1"])
    p2 = settings.get("petunjuk_baris_2", DEFAULT_SETTINGS["petunjuk_baris_2"])
    
    c.setFont("Helvetica", 6.9)
    c.setFillColor(colors.HexColor("#212121"))
    c.drawString(box_x + 110, box_y + box_h - 12, str(p1)[:82])
    c.drawString(box_x + 110, box_y + box_h - 24, str(p2)[:82])
    
    c.setFont("Helvetica-Bold", 6.8)
    c.setFillColor(colors.HexColor("#424242"))
    c.drawString(right_x + 8, box_y + box_h - 11, "CONTOH PENGISIAN:")
    
    c.setFont("Helvetica-Bold", 7.2)
    c.setFillColor(colors.HexColor("#2E7D32"))
    c.drawString(right_x + 8, box_y + box_h - 23, "[ X ] BENAR")
    
    c.setFillColor(colors.HexColor("#C62828"))
    c.drawString(right_x + 68, box_y + box_h - 23, "[ V ] [ O ] SALAH")
    
    return box_y

def draw_answer_grid(c, start_y, page_w, num_questions=45, is_f4=False, num_options=5):
    """Menggambar grid pilihan jawaban (mendukung 5 opsi A-E maupun 4 opsi A-D)."""
    all_opts = ["A", "B", "C", "D", "E"]
    options = all_opts[:4] if int(num_options) == 4 else all_opts[:5]
    num_cols = 3
    rows_per_col = 15
    
    grid_margin_x = CONTENT_MARGIN_X
    total_grid_w = page_w - 2 * grid_margin_x
    col_width = total_grid_w / num_cols
    
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(colors.HexColor("#1A237E"))
    c.drawCentredString(page_w / 2.0, start_y - 2, "- - -  LEMBAR JAWABAN PILIHAN GANDA (PILIH SATU JAWABAN TERBAIK)  - - -")
    
    col_header_y = start_y - (20 if is_f4 else 17)
    for col_i in range(num_cols):
        cx = grid_margin_x + (col_i * col_width)
        start_q = (col_i * rows_per_col) + 1
        end_q = min(start_q + rows_per_col - 1, num_questions)
        
        c.setFillColor(colors.HexColor("#E8EAF6"))
        c.setStrokeColor(colors.HexColor("#3F51B5"))
        c.setLineWidth(0.6)
        c.roundRect(cx + 4, col_header_y - 2, col_width - 8, 15 if is_f4 else 14, radius=2, fill=1, stroke=1)
        
        c.setFillColor(colors.HexColor("#1A237E"))
        c.setFont("Helvetica-Bold", 7.8 if is_f4 else 7.5)
        c.drawCentredString(cx + (col_width / 2.0), col_header_y + 2, f"SOAL NO. {start_q:02d} s.d. {end_q:02d}")
        
    row_start_y = col_header_y - (22 if is_f4 else 18)
    row_height = 31.5 if is_f4 else 27.0
    box_size = 15.0 if is_f4 else 14.5
    box_gap = (8.5 if len(options) == 4 else 6.2) if is_f4 else (7.8 if len(options) == 4 else 5.8)
    
    all_bubble_coords = {}
    
    for q in range(1, num_questions + 1):
        col_idx = (q - 1) // rows_per_col
        row_idx = (q - 1) % rows_per_col
        
        col_x = grid_margin_x + (col_idx * col_width)
        curr_y = row_start_y - (row_idx * row_height)
        
        c.setStrokeColor(colors.HexColor("#F0F0F0"))
        c.setLineWidth(0.5)
        c.line(col_x + 6, curr_y - 6, col_x + col_width - 6, curr_y - 6)
        
        c.setFont("Helvetica-Bold", 9.5 if is_f4 else 9.0)
        c.setFillColor(colors.black)
        c.drawRightString(col_x + 22, curr_y + 2, f"{q:2d}.")
        
        opt_start_x = col_x + 28
        all_bubble_coords[str(q)] = {}
        
        for idx, opt in enumerate(options):
            bx = opt_start_x + (idx * (box_size + box_gap))
            by = curr_y - 2
            
            c.setStrokeColor(colors.HexColor("#9E9E9E"))
            c.setLineWidth(0.8)
            c.roundRect(bx, by, box_size, box_size, radius=2.5, fill=0, stroke=1)
            
            c.setFont("Helvetica", 8.2 if is_f4 else 8.0)
            c.setFillColor(colors.HexColor("#9E9E9E"))
            c.drawCentredString(bx + (box_size / 2.0), by + 3.8, opt)
            
            all_bubble_coords[str(q)][opt] = {
                "x": round(bx, 2),
                "y": round(by, 2),
                "w": box_size,
                "h": box_size
            }
            
    return all_bubble_coords

def generate_pdf_template(filename, num_questions=45, settings=None, paper_size=None, logo_path=None):
    """Menghasilkan file PDF Template LJK (A4 atau F4/Folio) dengan kustomisasi penuh."""
    if settings is None:
        settings = load_settings()
        
    if paper_size is None:
        paper_size = settings.get("ukuran_kertas", "A4").upper()
    else:
        paper_size = paper_size.upper()
        
    if paper_size not in PAPER_SIZES:
        paper_size = "A4"
        
    num_options = int(settings.get("jumlah_opsi", 5))
    page_w, page_h = PAPER_SIZES[paper_size]
    is_f4 = (paper_size == "F4")
    markers = get_markers(page_w, page_h)
    
    c = canvas.Canvas(filename, pagesize=(page_w, page_h))
    script_dir = os.path.dirname(os.path.abspath(__file__))
    
    draw_corner_markers(c, markers)
    kop_bottom_y = draw_official_kop(c, script_dir, page_w, page_h, settings=settings)
    identity_meta = draw_student_identity_box(c, top_y=kop_bottom_y, page_w=page_w, is_f4=is_f4, settings=settings)
    inst_bottom_y = draw_instruction_box(c, top_y=identity_meta["bottom_y"], page_w=page_w, is_f4=is_f4, settings=settings)
    grid_start_y = inst_bottom_y - (26 if is_f4 else 20)
    bubble_meta = draw_answer_grid(c, start_y=grid_start_y, page_w=page_w, num_questions=num_questions, is_f4=is_f4, num_options=num_options)
    
    c.showPage()
    c.save()
    print(f"[OK] PDF LJK ({paper_size}) Berhasil Dibuat: {filename}")
    
    config = {
        "paper_size": paper_size,
        "page_width": round(page_w, 2),
        "page_height": round(page_h, 2),
        "num_questions": num_questions,
        "num_options": num_options,
        "markers": markers,
        "marker_size": MARKER_SIZE,
        "identity_box": identity_meta["identity_box"],
        "questions": bubble_meta,
        "settings": settings
    }
    
    config_filename = filename.replace(".pdf", "_config.json")
    with open(config_filename, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    print(f"[OK] Metadata Koordinat Disimpan: {config_filename}")
    return config_filename

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generator Template LJK A4 & F4 Customizable")
    parser.add_argument("--soal", type=int, choices=[40, 45], default=45, help="Jumlah soal (40 atau 45)")
    parser.add_argument("--kertas", type=str, choices=["A4", "F4", "a4", "f4"], default=None, help="Ukuran kertas (A4 atau F4)")
    parser.add_argument("--judul", type=str, default=None, help="Judul Asesmen")
    parser.add_argument("--tahun", type=str, default=None, help="Tahun Pelajaran")
    parser.add_argument("--semester", type=str, default=None, help="Semester")
    parser.add_argument("--output", type=str, default=None, help="File output PDF")
    args = parser.parse_args()
    
    active_settings = load_settings()
    if args.judul: active_settings["judul_asesmen"] = args.judul
    if args.tahun: active_settings["tahun_pelajaran"] = args.tahun
    if args.semester: active_settings["semester"] = args.semester
    if args.kertas: active_settings["ukuran_kertas"] = args.kertas.upper()
    
    paper_sz = active_settings.get("ukuran_kertas", "A4").upper()
    output_dir = os.path.dirname(os.path.abspath(__file__))
    
    if args.output:
        out_file = args.output
        generate_pdf_template(out_file, num_questions=args.soal, settings=active_settings, paper_size=paper_sz)
    else:
        out_specific = os.path.join(output_dir, f"LJK_SMA_{paper_sz}_{args.soal}_Soal.pdf")
        generate_pdf_template(out_specific, num_questions=args.soal, settings=active_settings, paper_size=paper_sz)
        out_default = os.path.join(output_dir, f"LJK_SMA_{args.soal}_Soal.pdf")
        generate_pdf_template(out_default, num_questions=args.soal, settings=active_settings, paper_size=paper_sz)
