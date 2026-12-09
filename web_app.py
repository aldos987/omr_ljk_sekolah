"""
Aplikasi Web OMR SMA YKPP PENDOPO (Full Kustomisasi Kop, Logo, Isi LJK & Koreksi Massal)
Memudahkan guru untuk:
1. Mengedit seluruh isi LJK dari browser:
   - Upload/ganti Logo Kiri & Logo Kanan
   - Edit seluruh baris teks Kop Surat (Yayasan, Nama Sekolah, SK, Alamat, Kontak, Akreditasi, Email)
   - Edit Judul Ujian, Tahun Pelajaran, Semester, Ukuran Kertas (A4 / F4 Folio), Opsi (A-E / A-D)
   - Edit Label Biodata Siswa & Kalimat Petunjuk Pengisian
2. Melihat Pratinjau LJK secara langsung (Live Preview) & Mengunduh PDF LJK Siap Cetak
3. Mengoreksi foto lembar jawaban siswa massal dan mengunduh Excel rekap nilai
"""

import os
import re
import io
import gc
import json
import glob
import shutil
import zipfile
from flask import Flask, request, render_template_string, send_file, redirect, url_for, flash, jsonify
import cv2
import numpy as np
import pandas as pd
from PIL import Image, ImageOps
from generate_ljk import generate_pdf_template, load_settings, DEFAULT_SETTINGS
from omr_grader import load_template_config, find_corner_markers, calibrate_and_warp, grade_exam
from omr_table_grader import grade_table_exam

ENGINE_VERSION = "v6.0 (Antrean Anti-Timeout + Absensi & Essay + Analisis Butir Soal + Bukti ZIP)"
BATCH_STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hasil_koreksi", "last_batch_state.json")
ROSTER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hasil_koreksi", "roster_siswa.json")

app = Flask(__name__)
app.secret_key = "omr_sma_ykpp_pendopo_secret"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
OUTPUT_FOLDER = os.path.join(BASE_DIR, "hasil_koreksi")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

# Simpan backup logo default jika belum ada
for default_logo, backup_logo in [
    ("logo_sumsel_clean.png", "default_logo_kiri.png"),
    ("logo_ykpp_clean.png", "default_logo_kanan.png")
]:
    src_p = os.path.join(BASE_DIR, default_logo)
    dst_p = os.path.join(BASE_DIR, backup_logo)
    if os.path.exists(src_p) and not os.path.exists(dst_p):
        shutil.copyfile(src_p, dst_p)

def render_all_previews(settings):
    """Me-render ulang PDF dan PNG pratinjau untuk A4 dan F4 sesuai pengaturan terbaru."""
    try:
        import pymupdf
        for sz in ["A4", "F4"]:
            for n in [40, 45]:
                s_copy = settings.copy()
                s_copy["ukuran_kertas"] = sz
                pdf_p = os.path.join(BASE_DIR, f"LJK_SMA_{sz}_{n}_Soal.pdf")
                generate_pdf_template(pdf_p, num_questions=n, settings=s_copy, paper_size=sz)
                if n == 45:
                    doc = pymupdf.open(pdf_p)
                    pix = doc[0].get_pixmap(dpi=150)
                    pix.save(os.path.join(BASE_DIR, f"Preview_LJK_SMA_{sz}_45_Soal.png"))
                    if sz == settings.get("ukuran_kertas", "A4"):
                        pix.save(os.path.join(BASE_DIR, "Preview_LJK_SMA_45_Soal.png"))
                    doc.close()
    except Exception as e:
        print("[WARN] Gagal me-render pratinjau:", e)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Sistem LJK & OMR Digital - Full Kustomisasi</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
    <style>
        body { background-color: #f4f6f9; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }
        .navbar-brand { font-weight: 700; letter-spacing: 0.5px; }
        .card { border: none; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.06); }
        .btn-primary { background-color: #1a237e; border-color: #1a237e; }
        .btn-primary:hover { background-color: #0d1642; border-color: #0d1642; }
        .nav-pills .nav-link.active { background-color: #1a237e; }
        .preview-box { border: 2px dashed #b0bec5; border-radius: 8px; padding: 12px; text-align: center; background: #fff; }
        .preview-img { max-height: 560px; width: auto; border: 1px solid #ddd; border-radius: 4px; }
        .accordion-button:not(.collapsed) { background-color: #e8eaf6; color: #1a237e; font-weight: 600; }
        .accordion-button { font-weight: 600; }
        .logo-thumb { height: 55px; width: auto; object-fit: contain; border: 1px solid #ddd; padding: 3px; border-radius: 6px; background: #fff; }
        .sticky-preview { position: sticky; top: 20px; }
    </style>
</head>
<body>

<nav class="navbar navbar-expand-lg navbar-dark bg-dark py-3">
    <div class="container">
        <a class="navbar-brand d-flex align-items-center" href="/">
            <i class="bi bi-file-earmark-check-fill text-warning me-2 fs-3"></i>
            <span>SISTEM OMR &amp; DESAIN LJK DIGITAL &bull; {{ settings.nama_sekolah }}</span>
        </a>
        <span class="badge bg-warning text-dark">A4 &amp; F4 Folio Ready</span>
    </div>
</nav>

<div class="container my-4">
    {% with messages = get_flashed_messages(with_categories=true) %}
      {% if messages %}
        {% for category, message in messages %}
          <div class="alert alert-{{ category }} alert-dismissible fade show shadow-sm" role="alert">
            <i class="bi bi-check-circle-fill me-1"></i> {{ message }}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
          </div>
        {% endfor %}
      {% endif %}
    {% endwith %}

    <ul class="nav nav-pills mb-4" id="mainTab" role="tablist">
        <li class="nav-item">
            <button class="nav-link {% if active_tab != 'grade' %}active{% endif %} px-4 py-2" id="design-tab" data-bs-toggle="pill" data-bs-target="#design-pane" type="button">
                <i class="bi bi-sliders me-2"></i>1. Edit Kop, Logo, Isi &amp; Unduh LJK
            </button>
        </li>
        <li class="nav-item ms-2">
            <button class="nav-link {% if active_tab == 'grade' %}active{% endif %} px-4 py-2" id="grade-tab" data-bs-toggle="pill" data-bs-target="#grade-pane" type="button">
                <i class="bi bi-check2-circle me-2"></i>2. Koreksi Nilai Otomatis
            </button>
        </li>
        <li class="nav-item ms-2">
            <button class="nav-link px-4 py-2" id="online-tab" data-bs-toggle="pill" data-bs-target="#online-pane" type="button">
                <i class="bi bi-globe me-2"></i>3. Akses Online &amp; Bagikan
            </button>
        </li>
    </ul>

    <div class="tab-content" id="mainTabContent">
        <!-- TAB 1: FULL EDITOR KOP, LOGO & ISI LJK -->
        <div class="tab-pane fade {% if active_tab != 'grade' %}show active{% endif %}" id="design-pane">
            <div class="row">
                <div class="col-lg-7">
                    <form method="POST" action="/save-settings" enctype="multipart/form-data">
                        <div class="accordion shadow-sm rounded-3 mb-3" id="ljkEditorAccordion">
                            
                            <!-- PANEL 1: PENGATURAN UJIAN & UKURAN KERTAS -->
                            <div class="accordion-item">
                                <h2 class="accordion-header">
                                    <button class="accordion-button" type="button" data-bs-toggle="collapse" data-bs-target="#collapseUjian">
                                        <i class="bi bi-journal-check me-2"></i>A. Judul Ujian, Tahun Pelajaran &amp; Ukuran Kertas (A4 / F4)
                                    </button>
                                </h2>
                                <div id="collapseUjian" class="accordion-collapse collapse show" data-bs-parent="#ljkEditorAccordion">
                                    <div class="accordion-body bg-white">
                                        <div class="row g-3">
                                            <div class="col-md-12">
                                                <label class="form-label fw-bold">Judul Asesmen / Ujian</label>
                                                <input type="text" class="form-control" name="judul_asesmen" value="{{ settings.judul_asesmen }}" required>
                                                <div class="form-text">Contoh: PENILAIAN AKHIR SEMESTER (PAS), PENILAIAN TENGAH SEMESTER (PTS), ASAT, TRY OUT, UJIAN SEKOLAH</div>
                                            </div>
                                            <div class="col-md-4">
                                                <label class="form-label fw-bold">Tahun Pelajaran</label>
                                                <input type="text" class="form-control" name="tahun_pelajaran" value="{{ settings.tahun_pelajaran }}" required>
                                            </div>
                                            <div class="col-md-4">
                                                <label class="form-label fw-bold">Semester</label>
                                                <select class="form-select" name="semester">
                                                    <option value="GANJIL" {% if settings.semester == 'GANJIL' %}selected{% endif %}>GANJIL</option>
                                                    <option value="GENAP" {% if settings.semester == 'GENAP' %}selected{% endif %}>GENAP</option>
                                                    <option value="" {% if not settings.semester %}selected{% endif %}>[Tanpa Semester]</option>
                                                </select>
                                            </div>
                                            <div class="col-md-4">
                                                <label class="form-label fw-bold text-danger">Ukuran Kertas Cetak</label>
                                                <select class="form-select border-primary fw-bold" name="ukuran_kertas" id="selectUkuranKertas" onchange="updatePaperPreview(this.value)">
                                                    <option value="A4" {% if settings.get('ukuran_kertas', 'A4') == 'A4' %}selected{% endif %}>Kertas A4 (210 x 297 mm)</option>
                                                    <option value="F4" {% if settings.get('ukuran_kertas') == 'F4' %}selected{% endif %}>Kertas F4 / Folio (215 x 330 mm)</option>
                                                </select>
                                            </div>
                                            <div class="col-md-8">
                                                <label class="form-label fw-bold">Keterangan Tingkat &amp; Kurikulum</label>
                                                <input type="text" class="form-control" name="keterangan_kelas" value="{{ settings.keterangan_kelas }}" required>
                                            </div>
                                            <div class="col-md-4">
                                                <label class="form-label fw-bold">Opsi Pilihan Ganda</label>
                                                <select class="form-select" name="jumlah_opsi">
                                                    <option value="5" {% if settings.get('jumlah_opsi', 5)|int == 5 %}selected{% endif %}>5 Opsi (A, B, C, D, E - SMA)</option>
                                                    <option value="4" {% if settings.get('jumlah_opsi', 5)|int == 4 %}selected{% endif %}>4 Opsi (A, B, C, D - SMP/SD)</option>
                                                </select>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            </div>

                            <!-- PANEL 2: EDIT KOP SURAT & UPLOAD LOGO -->
                            <div class="accordion-item">
                                <h2 class="accordion-header">
                                    <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#collapseKop">
                                        <i class="bi bi-building me-2"></i>B. Ganti Kop Sekolah &amp; Upload Logo (Kiri / Kanan)
                                    </button>
                                </h2>
                                <div id="collapseKop" class="accordion-collapse collapse" data-bs-parent="#ljkEditorAccordion">
                                    <div class="accordion-body bg-white">
                                        <div class="row g-3">
                                            <!-- Upload Logo Kiri & Kanan -->
                                            <div class="col-md-6">
                                                <div class="p-2 border rounded bg-light">
                                                    <div class="d-flex align-items-center mb-2">
                                                        <img src="/logo-img/kiri?t={{ timestamp }}" class="logo-thumb me-2" alt="Logo Kiri">
                                                        <div>
                                                            <label class="form-label fw-bold mb-0 small">Logo Kiri (Daerah/Provinsi)</label>
                                                            <div class="form-check form-switch mt-1">
                                                                <input class="form-check-input" type="checkbox" name="tampilkan_logo_kiri" id="chkLogoKiri" {% if settings.get('tampilkan_logo_kiri', True) %}checked{% endif %}>
                                                                <label class="form-check-label small" for="chkLogoKiri">Tampilkan di LJK</label>
                                                            </div>
                                                        </div>
                                                    </div>
                                                    <input type="file" class="form-control form-control-sm" name="file_logo_kiri" accept="image/*">
                                                    <div class="form-text" style="font-size: 0.72rem;">Pilih file .png/.jpg jika ingin mengganti logo kiri</div>
                                                </div>
                                            </div>
                                            <div class="col-md-6">
                                                <div class="p-2 border rounded bg-light">
                                                    <div class="d-flex align-items-center mb-2">
                                                        <img src="/logo-img/kanan?t={{ timestamp }}" class="logo-thumb me-2" alt="Logo Kanan">
                                                        <div>
                                                            <label class="form-label fw-bold mb-0 small">Logo Kanan (Yayasan/Sekolah)</label>
                                                            <div class="form-check form-switch mt-1">
                                                                <input class="form-check-input" type="checkbox" name="tampilkan_logo_kanan" id="chkLogoKanan" {% if settings.get('tampilkan_logo_kanan', True) %}checked{% endif %}>
                                                                <label class="form-check-label small" for="chkLogoKanan">Tampilkan di LJK</label>
                                                            </div>
                                                        </div>
                                                    </div>
                                                    <input type="file" class="form-control form-control-sm" name="file_logo_kanan" accept="image/*">
                                                    <div class="form-text" style="font-size: 0.72rem;">Pilih file .png/.jpg jika ingin mengganti logo kanan</div>
                                                </div>
                                            </div>

                                            <!-- Teks Kop Surat -->
                                            <div class="col-md-8">
                                                <label class="form-label fw-bold small">Baris 1: Nama Yayasan / Dinas Pendidikan</label>
                                                <input type="text" class="form-control form-control-sm" name="nama_yayasan" value="{{ settings.nama_yayasan }}">
                                            </div>
                                            <div class="col-md-4">
                                                <label class="form-label fw-bold small">Baris 2: Singkatan / Sub-Nama</label>
                                                <input type="text" class="form-control form-control-sm" name="singkatan_yayasan" value="{{ settings.singkatan_yayasan }}">
                                            </div>
                                            <div class="col-md-12">
                                                <label class="form-label fw-bold small">Baris 3: Nomor SK / Regulasi</label>
                                                <input type="text" class="form-control form-control-sm" name="sk_menkumham" value="{{ settings.sk_menkumham }}">
                                            </div>
                                            <div class="col-md-12">
                                                <label class="form-label fw-bold small text-primary">Baris 4: Nama Sekolah Utama (Huruf Besar)</label>
                                                <input type="text" class="form-control fw-bold" name="nama_sekolah" value="{{ settings.nama_sekolah }}" required>
                                            </div>
                                            <div class="col-md-12">
                                                <label class="form-label fw-bold small">Baris 5: Alamat Lengkap Sekolah</label>
                                                <input type="text" class="form-control form-control-sm" name="alamat_sekolah" value="{{ settings.alamat_sekolah }}">
                                            </div>
                                            <div class="col-md-12">
                                                <label class="form-label fw-bold small">Baris 6: Nomor Telepon &amp; Kode Pos</label>
                                                <input type="text" class="form-control form-control-sm" name="kontak_sekolah" value="{{ settings.kontak_sekolah }}">
                                            </div>
                                            <div class="col-md-6">
                                                <label class="form-label fw-bold small">Baris 7a: Status Akreditasi</label>
                                                <input type="text" class="form-control form-control-sm" name="akreditasi" value="{{ settings.akreditasi }}">
                                            </div>
                                            <div class="col-md-6">
                                                <label class="form-label fw-bold small">Baris 7b: Alamat Email</label>
                                                <input type="text" class="form-control form-control-sm" name="email" value="{{ settings.email }}">
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            </div>

                            <!-- PANEL 3: EDIT LABEL BIODATA & PETUNJUK PENGISIAN -->
                            <div class="accordion-item">
                                <h2 class="accordion-header">
                                    <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#collapseIsi">
                                        <i class="bi bi-card-checklist me-2"></i>C. Edit Label Biodata Siswa &amp; Kalimat Petunjuk LJK
                                    </button>
                                </h2>
                                <div id="collapseIsi" class="accordion-collapse collapse" data-bs-parent="#ljkEditorAccordion">
                                    <div class="accordion-body bg-white">
                                        <div class="row g-2">
                                            <div class="col-md-4">
                                                <label class="form-label small fw-bold">Label Biodata Baris 1</label>
                                                <input type="text" class="form-control form-control-sm" name="label_biodata_1" value="{{ settings.get('label_biodata_1', 'NAMA LENGKAP') }}">
                                            </div>
                                            <div class="col-md-4">
                                                <label class="form-label small fw-bold">Label Biodata Baris 2</label>
                                                <input type="text" class="form-control form-control-sm" name="label_biodata_2" value="{{ settings.get('label_biodata_2', 'NISN / NO. PESERTA') }}">
                                            </div>
                                            <div class="col-md-4">
                                                <label class="form-label small fw-bold">Label Biodata Baris 3</label>
                                                <input type="text" class="form-control form-control-sm" name="label_biodata_3" value="{{ settings.get('label_biodata_3', 'KELAS / RUANG') }}">
                                            </div>
                                            <div class="col-md-6">
                                                <label class="form-label small fw-bold">Label Biodata Baris 4</label>
                                                <input type="text" class="form-control form-control-sm" name="label_biodata_4" value="{{ settings.get('label_biodata_4', 'MATA PELAJARAN') }}">
                                            </div>
                                            <div class="col-md-6">
                                                <label class="form-label small fw-bold">Label Biodata Baris 5</label>
                                                <input type="text" class="form-control form-control-sm" name="label_biodata_5" value="{{ settings.get('label_biodata_5', 'HARI / TANGGAL') }}">
                                            </div>
                                            <div class="col-md-12 mt-2">
                                                <label class="form-label small fw-bold">Petunjuk Pengisian Baris 1</label>
                                                <input type="text" class="form-control form-control-sm" name="petunjuk_baris_1" value="{{ settings.get('petunjuk_baris_1', '') }}">
                                            </div>
                                            <div class="col-md-12">
                                                <label class="form-label small fw-bold">Petunjuk Pengisian Baris 2</label>
                                                <input type="text" class="form-control form-control-sm" name="petunjuk_baris_2" value="{{ settings.get('petunjuk_baris_2', '') }}">
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- TOMBOL AKSI SIMPAN, PREVIEW & DOWNLOAD -->
                        <div class="card p-3">
                            <div class="d-flex gap-2 flex-wrap mb-2">
                                <button type="submit" name="action" value="preview_only" class="btn btn-warning fw-bold flex-fill">
                                    <i class="bi bi-arrow-repeat me-1"></i> Simpan Perubahan &amp; Perbarui Pratinjau
                                </button>
                                <button type="submit" name="action" value="reset_default" class="btn btn-outline-secondary btn-sm" onclick="return confirm('Kembalikan Kop & Logo ke pengaturan awal SMA YKPP Pendopo?')">
                                    <i class="bi bi-arrow-counterclockwise"></i> Reset Default
                                </button>
                            </div>
                            <div class="d-flex gap-2 flex-wrap">
                                <button type="submit" name="action" value="generate_45" class="btn btn-primary btn-lg flex-fill" id="btnDownload45">
                                    <i class="bi bi-file-earmark-pdf me-1"></i> Unduh PDF {{ settings.get('ukuran_kertas', 'A4') }} (45 Soal)
                                </button>
                                <button type="submit" name="action" value="generate_40" class="btn btn-outline-primary btn-lg flex-fill" id="btnDownload40">
                                    <i class="bi bi-file-earmark-pdf me-1"></i> Unduh PDF {{ settings.get('ukuran_kertas', 'A4') }} (40 Soal)
                                </button>
                            </div>
                            <div class="mt-3 p-2 bg-light rounded border small text-secondary">
                                <i class="bi bi-download text-primary me-1"></i>
                                <strong>Pintasan Unduh Langsung:</strong>
                                <a href="/download-preset/A4/45" class="ms-2 badge bg-primary text-decoration-none">PDF A4 - 45 Soal</a>
                                <a href="/download-preset/A4/40" class="ms-1 badge bg-primary text-decoration-none">PDF A4 - 40 Soal</a>
                                <a href="/download-preset/F4/45" class="ms-1 badge bg-success text-decoration-none">PDF F4 (Folio) - 45 Soal</a>
                                <a href="/download-preset/F4/40" class="ms-1 badge bg-success text-decoration-none">PDF F4 (Folio) - 40 Soal</a>
                            </div>
                        </div>
                    </form>
                </div>

                <!-- KOLOM KANAN: PRATINJAU LJK -->
                <div class="col-lg-5">
                    <div class="card p-3 text-center sticky-preview">
                        <h6 class="fw-bold text-secondary mb-2" id="previewTitle">
                            {% if settings.get('ukuran_kertas') == 'F4' %}
                                Pratinjau Lembar LJK Resmi (Kertas F4 / Folio - 215 x 330 mm)
                            {% else %}
                                Pratinjau Lembar LJK Resmi (Kertas A4 - 210 x 297 mm)
                            {% endif %}
                        </h6>
                        <div class="preview-box">
                            <img id="previewImageElement" src="/preview-img?kertas={{ settings.get('ukuran_kertas', 'A4') }}&t={{ timestamp }}" class="preview-img img-fluid shadow-sm" alt="Preview LJK">
                        </div>
                        <div class="mt-3">
                            <span class="badge bg-success py-2 px-3" id="previewBadge">
                                <i class="bi bi-shield-check me-1"></i>
                                {% if settings.get('ukuran_kertas') == 'F4' %}
                                    Siap Dicetak ke Ukuran Kertas F4 / Folio (215 x 330 mm)
                                {% else %}
                                    Siap Dicetak ke Ukuran Kertas A4 (210 x 297 mm)
                                {% endif %}
                            </span>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- TAB 2: KOREKSI NILAI MASSAL -->
        <div class="tab-pane fade {% if active_tab == 'grade' %}show active{% endif %}" id="grade-pane">
            <div class="card p-4">
                <h5 class="card-title text-primary mb-3">
                    <i class="bi bi-camera me-2"></i>Koreksi Foto / Scan Lembar Jawaban Siswa
                </h5>
                <form id="gradeForm" method="POST" action="/grade-batch" enctype="multipart/form-data" onsubmit="return startQueuedGrading(event)">
                    <div class="row g-3">
                        <div class="col-md-12">
                            <label class="form-label fw-bold text-danger">1. Pilih Mode Format Lembar Jawaban (LJK)</label>
                            <div class="row g-2">
                                <div class="col-md-6">
                                    <div class="form-check p-3 border rounded bg-light h-100">
                                        <input class="form-check-input" type="radio" name="ljk_mode" id="modeMarker" value="marker" {% if last_mode != 'tabel' %}checked{% endif %} onchange="toggleGradeMode()">
                                        <label class="form-check-label fw-bold" for="modeMarker">
                                            <i class="bi bi-bounding-box-circles text-primary me-1"></i> Format LJK 4-Marker (A4 / F4 - 40/45 Soal)
                                        </label>
                                        <div class="small text-muted mt-1">Untuk LJK yang dicetak dari Tab 1 (memiliki 4 kotak hitam di sudut kertas).</div>
                                    </div>
                                </div>
                                <div class="col-md-6">
                                    <div class="form-check p-3 border rounded bg-light h-100">
                                        <input class="form-check-input" type="radio" name="ljk_mode" id="modeTabel" value="tabel" {% if last_mode == 'tabel' %}checked{% endif %} onchange="toggleGradeMode()">
                                        <label class="form-check-label fw-bold" for="modeTabel">
                                            <i class="bi bi-table text-success me-1"></i> Format Tabel Bergaris (Tanpa Marker - PG + Essay)
                                        </label>
                                        <div class="small text-muted mt-1">Untuk LJK konvensional berbentuk 2 tabel PG bergaris (misal 30 soal PG + Uraian/Essay di bawahnya).</div>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- OPSI KHUSUS MODE 4-MARKER -->
                        <div class="col-md-4 mode-marker-opt">
                            <label class="form-label fw-bold">Ukuran Kertas LJK (4-Marker)</label>
                            <select class="form-select" name="paper_size" id="gradePaperSize">
                                <option value="A4" {% if settings.get('ukuran_kertas', 'A4') == 'A4' %}selected{% endif %}>Kertas A4 (210 x 297 mm)</option>
                                <option value="F4" {% if settings.get('ukuran_kertas') == 'F4' %}selected{% endif %}>Kertas F4 / Folio (215 x 330 mm)</option>
                            </select>
                        </div>
                        <div class="col-md-4 mode-marker-opt">
                            <label class="form-label fw-bold">Jumlah Soal Ujian (4-Marker)</label>
                            <select class="form-select" name="num_questions">
                                <option value="45" selected>45 Butir Soal</option>
                                <option value="40">40 Butir Soal</option>
                            </select>
                        </div>

                        <!-- OPSI KHUSUS MODE TABEL BERGARIS -->
                        <div class="col-md-3 mode-tabel-opt" style="display:none;">
                            <label class="form-label fw-bold text-success">Jumlah Soal PG (Tabel)</label>
                            <input type="number" class="form-control" name="table_questions" value="30" min="5" max="100">
                            <div class="form-text">Contoh: 30 (Kiri 1-15, Kanan 16-30)</div>
                        </div>
                        <div class="col-md-3 mode-tabel-opt" style="display:none;">
                            <label class="form-label fw-bold text-success">Jumlah Blok Tabel PG</label>
                            <select class="form-select" name="num_tables">
                                <option value="2" selected>2 Tabel (Kiri &amp; Kanan)</option>
                                <option value="1">1 Tabel Tunggal</option>
                                <option value="3">3 Tabel (Kiri, Tengah, Kanan)</option>
                            </select>
                        </div>
                        <div class="col-md-2 mode-tabel-opt" style="display:none;">
                            <label class="form-label fw-bold text-success">Opsi PG</label>
                            <select class="form-select" name="table_options">
                                <option value="5" selected>5 Opsi (A-E)</option>
                                <option value="4">4 Opsi (A-D)</option>
                            </select>
                        </div>

                        <div class="col-md-4">
                            <label class="form-label fw-bold">Upload File Foto / Scan LJK</label>
                            <input type="file" class="form-control" id="photosInput" name="photos" multiple accept="image/*" required>
                            <div class="form-text"><b>Bebas pilih 1 sampai 100+ foto sekaligus!</b> Diproses otomatis 1-per-1 (anti-timeout Render).</div>
                        </div>

                        <!-- PENGATURAN PENSKORAN & SENSITIVITAS -->
                        <div class="col-md-4">
                            <label class="form-label fw-bold text-primary">Sistem Penskoran Nilai PG</label>
                            <select class="form-select" name="scoring_mode" id="scoringMode" onchange="toggleScoringInput()">
                                <option value="per_soal" {% if last_scoring_mode != 'skala_100' %}selected{% endif %}>Poin per Soal Benar (Contoh: 2 poin/soal)</option>
                                <option value="skala_100" {% if last_scoring_mode == 'skala_100' %}selected{% endif %}>Skala Penuh 0 - 100 Otomatis</option>
                            </select>
                        </div>
                        <div class="col-md-4" id="poinPerSoalWrap">
                            <label class="form-label fw-bold text-primary">Poin per 1 Soal Benar</label>
                            <input type="number" step="0.1" min="0.1" max="100" class="form-control fw-bold" name="points_per_question" value="{{ last_points or '2' }}">
                            <div class="form-text">Default: <b>2 poin/soal</b> (30 soal = 60 poin).</div>
                        </div>
                        <div class="col-md-4">
                            <label class="form-label fw-bold text-success">Sensitivitas Coretan Tipis</label>
                            <select class="form-select" name="sensitivity">
                                <option value="high" {% if last_sensitivity != 'normal' and last_sensitivity != 'strict' %}selected{% endif %}>Tinggi - Peka Coretan Tipis (Rekomendasi)</option>
                                <option value="normal" {% if last_sensitivity == 'normal' %}selected{% endif %}>Normal (Standar)</option>
                                <option value="strict" {% if last_sensitivity == 'strict' %}selected{% endif %}>Ketat (Hanya Coretan Tebal)</option>
                            </select>
                            <div class="form-text">Mode <b>Tinggi</b> membaca silangan pensil/pulpen tipis.</div>
                        </div>
                        <div class="col-md-12">
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <label class="form-label fw-bold mb-0">Kunci Jawaban (Pilihan Ganda) <span class="text-danger">*</span></label>
                                <span id="keyCountBadge" class="badge bg-secondary">0 kunci terbaca</span>
                            </div>
                            <textarea class="form-control font-monospace" id="answerKeysInput" name="answer_keys" rows="4" required oninput="updateKeyCount()" placeholder="Bebas pilih format yang paling nyaman:&#10;• 1. E, 2. B, 3. D ...  atau  1:E, 2:B, 3:D ...&#10;• E B D B B D A E ...  atau  EBDBBDAE... (rapat tanpa spasi)&#10;• Copy-paste langsung dari tabel Word / Excel">{{ last_answer_keys or '' }}</textarea>
                            <div class="form-text">Pastikan lencana di kanan atas menunjukkan jumlah kunci yang sesuai (misal: <b>30 kunci terbaca</b>) sebelum klik koreksi.</div>
                        </div>
                        <div class="col-md-12">
                            <div class="d-flex align-items-center gap-2 flex-wrap">
                                <button type="submit" id="btnStartGrade" class="btn btn-success btn-lg px-5">
                                    <i class="bi bi-gear-wide-connected me-2"></i>Mulai Koreksi Otomatis
                                </button>
                                <button type="button" id="btnCancelQueue" class="btn btn-outline-danger btn-lg" style="display:none;" onclick="cancelQueuedGrading()">
                                    <i class="bi bi-stop-circle me-1"></i> Hentikan Antrean
                                </button>
                            </div>
                        </div>
                    </div>
                </form>

                <!-- PANEL OPSIONAL: DAFTAR ABSENSI KELAS (PILIH NAMA 1-KLIK) -->
                <div class="mt-4 border rounded bg-white">
                    <div class="d-flex justify-content-between align-items-center p-3 bg-light border-bottom flex-wrap gap-2" style="cursor:pointer;" data-bs-toggle="collapse" data-bs-target="#rosterCollapse">
                        <div>
                            <i class="bi bi-people-fill text-primary me-2"></i>
                            <strong>Daftar Absensi Nama Siswa (Opsional — untuk Pilih Nama 1-Klik)</strong>
                            <span id="rosterCountBadge" class="badge bg-secondary ms-2">0 siswa dimuat</span>
                        </div>
                        <span class="small text-primary fw-bold"><i class="bi bi-chevron-down me-1"></i>Buka / Tutup</span>
                    </div>
                    <div id="rosterCollapse" class="collapse p-3">
                        <div class="row g-3">
                            <div class="col-md-5">
                                <label class="form-label fw-bold small">Cara 1: Upload File Excel / CSV Absensi</label>
                                <input type="file" id="rosterFileInput" class="form-control form-control-sm" accept=".xlsx,.xls,.csv">
                                <div class="form-text">Otomatis mendeteksi kolom <b>Nama</b> dan <b>Kelas</b> (jika ada).</div>
                                <label class="form-label fw-bold small mt-2">Kelas Default (Opsional)</label>
                                <input type="text" id="rosterDefaultKelas" class="form-control form-control-sm" placeholder="Contoh: X TKJ 1 / XII IPA 2">
                            </div>
                            <div class="col-md-7">
                                <label class="form-label fw-bold small">Cara 2: Tempel Langsung dari Excel / Ketik (1 baris = 1 siswa)</label>
                                <textarea id="rosterTextInput" class="form-control form-control-sm font-monospace" rows="4" placeholder="Bisa copy-paste langsung kolom Nama &amp; Kelas dari Excel:&#10;AMINA LESTARI PUTRI, X TKJ 1&#10;DEVIN SAPUTRA, X TKJ 1&#10;BUDI SANTOSO"></textarea>
                            </div>
                            <div class="col-12 d-flex align-items-center gap-2 flex-wrap">
                                <button type="button" class="btn btn-primary btn-sm px-3" onclick="saveRosterData()">
                                    <i class="bi bi-save me-1"></i> Simpan Daftar Absensi
                                </button>
                                <button type="button" class="btn btn-outline-danger btn-sm" onclick="clearRosterData()">
                                    <i class="bi bi-trash me-1"></i> Hapus Daftar
                                </button>
                                <span id="rosterStatusMsg" class="small fw-bold text-success"></span>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- PANEL PROGRESS BAR ANTREAN REAL-TIME -->
                <div id="queueProgressPanel" class="mt-4 p-3 border rounded bg-light" style="display:none;">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <span class="fw-bold text-primary" id="queueStatusText">Menyiapkan antrean koreksi...</span>
                        <span class="badge bg-primary fs-6" id="queuePercentBadge">0%</span>
                    </div>
                    <div class="progress" style="height: 22px;">
                        <div id="queueProgressBar" class="progress-bar progress-bar-striped progress-bar-animated bg-success fw-bold" role="progressbar" style="width: 0%;">0 / 0</div>
                    </div>
                    <div class="small text-muted mt-1" id="queueSubText">Foto otomatis dikompresi ringan di browser sebelum dikirim 1-per-1 agar cepat &amp; anti-timeout.</div>
                </div>

                <!-- PANEL HASIL REKAPITULASI (MUNCUL LIVE BARIS DEMI BARIS) -->
                <div id="resultsSection" style="{% if not rekap_results %}display:none;{% endif %}">
                <hr class="my-4">
                <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
                    <h5 class="fw-bold text-success m-0"><i class="bi bi-table me-2"></i>Hasil Rekapitulasi Nilai Siswa <span id="liveCountBadge" class="badge bg-success ms-1">{% if rekap_results %}{{ rekap_results|length }} lembar{% endif %}</span></h5>
                    <div class="d-flex flex-wrap gap-2">
                        <button type="button" class="btn btn-outline-primary btn-sm fw-bold" onclick="openItemAnalysisModal()">
                            <i class="bi bi-bar-chart-line me-1"></i> Analisis Butir Soal
                        </button>
                        <a href="/download-excel" class="btn btn-success btn-sm fw-bold">
                            <i class="bi bi-file-earmark-excel me-1"></i> Unduh Excel (+ Analisis Soal)
                        </a>
                        <a href="/download-proofs-zip" class="btn btn-dark btn-sm fw-bold">
                            <i class="bi bi-file-earmark-zip me-1"></i> Unduh Semua Bukti (.zip)
                        </a>
                    </div>
                </div>
                <div class="alert alert-light border py-2 px-3 small mb-3">
                    <strong>Keterangan Warna &amp; Kolom:</strong>
                    <span class="badge bg-success ms-1">Hijau</span> Benar / Kunci &bull;
                    <span class="badge bg-danger ms-1">Merah</span> Salah &bull;
                    <span class="badge bg-warning text-dark ms-1">Kuning</span> Kosong &bull;
                    <span class="badge ms-1" style="background-color:#9c27b0;">Ungu</span> Ganda &bull;
                    <span class="badge bg-secondary ms-1">Abu-abu</span> Coretan Ralat (=) Diabaikan &bull;
                    <span class="text-muted"><b>Nilai Akhir = Skor PG + Nilai Essay</b> &bull; Klik <b>Cek / Edit Cepat</b> untuk mengisi Nama, Nilai Essay, &amp; verifikasi PG.</span>
                </div>
                <div class="table-responsive">
                    <table class="table table-bordered table-hover align-middle">
                        <thead class="table-dark">
                            <tr>
                                <th>No</th>
                                <th>Nama Siswa / File</th>
                                <th>Kelas</th>
                                <th>Skor PG</th>
                                <th>Essay</th>
                                <th>Nilai Akhir</th>
                                <th>Benar</th>
                                <th>Salah</th>
                                <th>Kosong</th>
                                <th>Ganda</th>
                                <th>Total</th>
                                <th>Foto Identitas</th>
                                <th>Bukti Koreksi / Aksi</th>
                            </tr>
                        </thead>
                        <tbody id="rekapTableBody">
                            {% if rekap_results %}
                            {% for r in rekap_results %}
                            <tr id="row-student-{{ loop.index0 }}">
                                <td>{{ loop.index }}</td>
                                <td>
                                    <div class="fw-bold text-primary" id="nama-student-{{ loop.index0 }}">{{ r.get('Nama Siswa') or r['Nama File'] }}</div>
                                    <div class="small text-muted" style="font-size:0.78rem;">File: {{ r['Nama File'] }} &bull; {{ r.get('Format LJK', 'A4') }}</div>
                                    <div class="small text-warning-emphasis" id="note-student-{{ loop.index0 }}">{{ r.get('Catatan Cek', '') }}</div>
                                    {% if r.get('Keterangan') %}
                                    <div class="small text-danger">{{ r['Keterangan'] }}</div>
                                    {% endif %}
                                </td>
                                <td class="small fw-bold" id="kelas-student-{{ loop.index0 }}">{{ r.get('Kelas', '-') or '-' }}</td>
                                <td><span class="badge bg-info text-dark" id="pg-student-{{ loop.index0 }}">{{ r.get('Nilai PG', r['Nilai Akhir']) }}</span></td>
                                <td><span class="badge bg-secondary" id="essay-student-{{ loop.index0 }}">{{ r.get('Nilai Essay', 0) }}</span></td>
                                <td><span class="badge bg-primary fs-6" id="score-student-{{ loop.index0 }}">{{ r['Nilai Akhir'] }}</span></td>
                                <td class="text-success fw-bold" id="benar-student-{{ loop.index0 }}">{{ r['Benar'] }}</td>
                                <td class="text-danger fw-bold" id="salah-student-{{ loop.index0 }}">{{ r['Salah'] }}</td>
                                <td class="text-muted fw-bold" id="kosong-student-{{ loop.index0 }}">{{ r['Kosong'] }}</td>
                                <td class="fw-bold" style="color:#9c27b0;" id="ganda-student-{{ loop.index0 }}">{{ r.get('Ganda', 0) }}</td>
                                <td class="small text-dark fw-bold" id="total-student-{{ loop.index0 }}">{{ r.get('Total Soal', r['Benar'] + r['Salah'] + r['Kosong'] + r.get('Ganda', 0)) }}</td>
                                <td>
                                    {% if r.get('id_crop_url') %}
                                    <a href="{{ r['id_crop_url'] }}" target="_blank">
                                        <img src="{{ r['id_crop_url'] }}" style="max-height: 55px; max-width: 220px;" class="border rounded" alt="Identitas">
                                    </a>
                                    {% else %}
                                    -
                                    {% endif %}
                                </td>
                                <td>
                                    {% if r.get('annotated_url') %}
                                    <button type="button" class="btn btn-sm {% if r.get('Ganda', 0) > 0 or r.get('Kosong', 0) > 0 or r.get('Catatan Cek') %}btn-warning fw-bold{% else %}btn-outline-dark{% endif %} mb-1" onclick="openVerifyModal({{ loop.index0 }})">
                                        <i class="bi bi-pencil-square"></i> Cek / Edit Cepat
                                    </button>
                                    <a href="{{ r['annotated_url'] }}" target="_blank" class="btn btn-sm btn-outline-primary mb-1">
                                        <i class="bi bi-eye"></i> Hasil Koreksi
                                    </a>
                                    {% endif %}
                                    {% if r.get('essay_crop_url') %}
                                    <a href="{{ r['essay_crop_url'] }}" target="_blank" class="btn btn-sm btn-outline-success mb-1">
                                        <i class="bi bi-file-text"></i> Lihat Essay
                                    </a>
                                    {% endif %}
                                </td>
                            </tr>
                            {% endfor %}
                            {% endif %}
                        </tbody>
                    </table>
                </div>
                </div>

                <!-- MODAL VERIFIKASI, INPUT NAMA SISWA, NILAI ESSAY & KOREKSI CEPAT 1-KLIK -->
                <div class="modal fade" id="verifyModal" tabindex="-1" aria-hidden="true">
                    <div class="modal-dialog modal-xl modal-dialog-scrollable">
                        <div class="modal-content">
                            <div class="modal-header bg-dark text-white">
                                <h5 class="modal-title"><i class="bi bi-shield-check text-warning me-2"></i>Verifikasi &amp; Input Nilai: <span id="modalStudentName"></span></h5>
                                <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal"></button>
                            </div>
                            <div class="modal-body">
                                <!-- KARTU IDENTITAS SISWA + PILIH ABSENSI 1-KLIK + NILAI ESSAY -->
                                <div class="card border-primary bg-light mb-3">
                                    <div class="card-body py-2 px-3">
                                        <div class="row g-2 align-items-center">
                                            <div class="col-lg-5 text-center">
                                                <div class="small text-muted fw-bold mb-1">Foto Tulisan Biodata Siswa (untuk Pencocokan Nama):</div>
                                                <a id="modalIdImgLink" href="#" target="_blank">
                                                    <img id="modalIdImg" src="" class="img-fluid border rounded bg-white" style="max-height: 95px;" alt="Foto Identitas Siswa">
                                                </a>
                                            </div>
                                            <div class="col-lg-7">
                                                <div class="row g-2">
                                                    <div class="col-12" id="modalRosterPickerWrap" style="display:none;">
                                                        <label class="form-label small fw-bold text-primary mb-0">Pilih Cepat dari Daftar Absensi (1-Klik):</label>
                                                        <select id="modalRosterSelect" class="form-select form-select-sm border-primary" onchange="applyRosterChoice(this.value)">
                                                            <option value="">-- Pilih nama siswa dari absensi --</option>
                                                        </select>
                                                    </div>
                                                    <div class="col-md-5">
                                                        <label class="form-label small fw-bold mb-0">Nama Siswa</label>
                                                        <input type="text" id="modalInputNama" list="rosterDatalist" class="form-control form-control-sm fw-bold" placeholder="Ketik / pilih nama siswa...">
                                                        <datalist id="rosterDatalist"></datalist>
                                                    </div>
                                                    <div class="col-md-3">
                                                        <label class="form-label small fw-bold mb-0">Kelas</label>
                                                        <input type="text" id="modalInputKelas" class="form-control form-control-sm" placeholder="Contoh: X TKJ 1">
                                                    </div>
                                                    <div class="col-md-4">
                                                        <label class="form-label small fw-bold text-success mb-0">Nilai Essay / Uraian</label>
                                                        <input type="number" id="modalInputEssay" class="form-control form-control-sm fw-bold border-success" step="0.5" min="0" max="100" value="0" oninput="updateCombinedScorePreview()">
                                                    </div>
                                                    <div class="col-12">
                                                        <div class="small fw-bold text-dark bg-white border rounded px-2 py-1 d-flex justify-content-between align-items-center flex-wrap">
                                                            <span id="modalCombinedPreview">Skor PG: 0 + Essay: 0 = <b>Nilai Akhir: 0</b></span>
                                                            <span class="text-muted" id="modalStudentIdxLabel"></span>
                                                        </div>
                                                    </div>
                                                </div>
                                            </div>
                                        </div>
                                    </div>
                                </div>

                                <div class="row g-3">
                                    <div class="col-lg-6">
                                        <div class="text-center">
                                            <div class="small text-muted mb-1 fw-bold">Zoom Foto Tabel PG Siswa (Cocokkan dengan Pilihan Kanan):</div>
                                            <img id="modalTableImg" src="" class="img-fluid border rounded shadow-sm" style="max-height: 460px;" alt="Tabel LJK">
                                            <div class="mt-2 small text-secondary" id="modalStudentNotes"></div>
                                        </div>
                                        <div id="modalEssayWrap" class="mt-3 pt-2 border-top text-center" style="display:none;">
                                            <div class="d-flex justify-content-between align-items-center mb-1">
                                                <span class="small fw-bold text-success"><i class="bi bi-file-text me-1"></i>Foto Jawaban Uraian / Essay Siswa:</span>
                                                <a id="modalEssayFullLink" href="#" target="_blank" class="btn btn-xs btn-outline-success py-0 px-2 small">Perbesar di Tab Baru</a>
                                            </div>
                                            <img id="modalEssayImg" src="" class="img-fluid border rounded shadow-sm" style="max-height: 420px;" alt="Jawaban Essay">
                                        </div>
                                    </div>
                                    <div class="col-lg-6">
                                        <div class="d-flex justify-content-between align-items-center mb-2">
                                            <span class="fw-bold text-primary">Rincian Jawaban PG Terbaca vs Kunci</span>
                                            <span class="badge bg-info text-dark">Ubah nomor jika perlu, lalu Simpan</span>
                                        </div>
                                        <div id="modalAnswersGrid" class="row g-2"></div>
                                    </div>
                                </div>
                            </div>
                            <div class="modal-footer justify-content-between flex-wrap gap-2">
                                <div class="d-flex align-items-center gap-2">
                                    <button type="button" id="btnPrevStudent" class="btn btn-outline-secondary btn-sm" onclick="navigateVerifyStudent(-1)">
                                        <i class="bi bi-arrow-left"></i> Sebelumnya
                                    </button>
                                    <div id="modalSaveStatus" class="small fw-bold text-success"></div>
                                </div>
                                <div class="d-flex align-items-center gap-2 flex-wrap">
                                    <button type="button" class="btn btn-secondary btn-sm" data-bs-dismiss="modal">Tutup</button>
                                    <button type="button" class="btn btn-success btn-sm fw-bold px-3" onclick="saveVerifiedAnswers(false)">
                                        <i class="bi bi-check-circle me-1"></i> Simpan &amp; Update Excel
                                    </button>
                                    <button type="button" id="btnSaveAndNext" class="btn btn-primary btn-sm fw-bold px-3" onclick="saveVerifiedAnswers(true)">
                                        Simpan &amp; Siswa Berikutnya <i class="bi bi-arrow-right ms-1"></i>
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- MODAL ANALISIS BUTIR SOAL OTOMATIS -->
                <div class="modal fade" id="itemAnalysisModal" tabindex="-1" aria-hidden="true">
                    <div class="modal-dialog modal-xl modal-dialog-scrollable">
                        <div class="modal-content">
                            <div class="modal-header bg-primary text-white">
                                <h5 class="modal-title"><i class="bi bi-bar-chart-line me-2"></i>Analisis Butir Soal Otomatis (Tersedia Juga di Sheet ke-2 Excel)</h5>
                                <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal"></button>
                            </div>
                            <div class="modal-body">
                                <div id="analysisSummaryCards" class="row g-2 mb-3"></div>
                                <div class="table-responsive">
                                    <table class="table table-sm table-bordered table-hover align-middle text-center">
                                        <thead class="table-dark">
                                            <tr>
                                                <th>No</th>
                                                <th>Kunci</th>
                                                <th>Benar</th>
                                                <th>Salah</th>
                                                <th>Kosong</th>
                                                <th>Ganda</th>
                                                <th>% Benar</th>
                                                <th>Indeks (P)</th>
                                                <th>Kategori</th>
                                                <th>A</th>
                                                <th>B</th>
                                                <th>C</th>
                                                <th>D</th>
                                                <th>E</th>
                                            </tr>
                                        </thead>
                                        <tbody id="analysisTableBody"></tbody>
                                    </table>
                                </div>
                            </div>
                            <div class="modal-footer">
                                <a href="/download-excel" class="btn btn-success btn-sm fw-bold"><i class="bi bi-file-earmark-excel me-1"></i> Unduh Excel Lengkap (2 Sheet)</a>
                                <button type="button" class="btn btn-secondary btn-sm" data-bs-dismiss="modal">Tutup</button>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- TAB 3: AKSES ONLINE & BAGIKAN KE REKAN GURU -->
        <div class="tab-pane fade" id="online-pane">
            <div class="row g-4">
                <div class="col-md-6">
                    <div class="card p-4 h-100">
                        <h5 class="text-primary fw-bold"><i class="bi bi-wifi me-2"></i>Opsi 1: Akses Bersama via Wi-Fi Sekolah / Hotspot</h5>
                        <p class="text-muted small">Rekan guru di ruang guru yang terhubung ke Wi-Fi atau Hotspot yang sama dapat langsung membuka aplikasi ini dari HP atau Laptop mereka tanpa menginstal apa pun:</p>
                        <div class="p-3 bg-light border rounded text-center my-2">
                            <div class="small text-secondary">Ketik alamat ini di Browser HP / Laptop Rekan Guru:</div>
                            <div class="fs-4 fw-bold text-primary mt-1">http://{{ local_ip }}:5000</div>
                        </div>
                        <ul class="small text-secondary mt-3 mb-0">
                            <li>Bisa langsung mengedit dan mengunduh PDF LJK A4/F4 dari HP.</li>
                            <li>Bisa langsung memfoto lembar jawaban siswa dengan kamera HP dan mengunggahnya untuk dikoreksi!</li>
                        </ul>
                    </div>
                </div>
                <div class="col-md-6">
                    <div class="card p-4 h-100">
                        <h5 class="text-success fw-bold"><i class="bi bi-cloud-check me-2"></i>Opsi 2: Buat Online via Internet Publik (Dari Mana Saja)</h5>
                        <p class="text-muted small">Jika rekan guru berada di rumah masing-masing (beda jaringan internet):</p>
                        <ol class="small text-secondary">
                            <li class="mb-2"><strong>Cara Instan 1-Klik via Serveo.net (Gratis &amp; Cepat):</strong><br>
                                Jalankan file <code>BUKA_ONLINE_INTERNET.bat</code> di folder proyek. Aplikasi akan membuat link publik cepat <code>https://xxxx.serveousercontent.com</code> yang bisa diakses dari HP/Laptop di mana saja tanpa antrean!</li>
                            <li><strong>Cara Hosting Cloud Gratis 24 Jam (Render / HuggingFace / Railway):</strong><br>
                                Di dalam folder sudah disiapkan file <code>Dockerfile</code> dan <code>Procfile</code> standar cloud. Anda cukup unggah ke akun gratis Render.com atau Hugging Face Spaces agar aktif 24 jam tanpa perlu menyalakan laptop.</li>
                        </ol>
                    </div>
                </div>
            </div>
        </div>
    </div>
</div>

<footer class="text-center text-muted py-4 mt-5 border-top">
    <small>&copy; 2026 {{ settings.nama_sekolah }} &bull; Sistem OMR &amp; Desain LJK Digital (A4 &amp; F4 Folio) &bull; <span class="badge bg-light text-dark border">Engine {{ engine_version }}</span></small>
</footer>

<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
<script>
function updatePaperPreview(paperSize) {
    const titleEl = document.getElementById('previewTitle');
    const badgeEl = document.getElementById('previewBadge');
    const imgEl = document.getElementById('previewImageElement');
    const btn45 = document.getElementById('btnDownload45');
    const btn40 = document.getElementById('btnDownload40');
    const gradeSelect = document.getElementById('gradePaperSize');

    const labelDetail = (paperSize === 'F4')
        ? 'Kertas F4 / Folio (215 x 330 mm)'
        : 'Kertas A4 (210 x 297 mm)';

    titleEl.textContent = 'Pratinjau Lembar LJK Resmi (' + labelDetail + ')';
    badgeEl.innerHTML = '<i class="bi bi-shield-check me-1"></i> Siap Dicetak ke Ukuran ' + labelDetail;
    btn45.innerHTML = '<i class="bi bi-file-earmark-pdf me-1"></i> Unduh PDF ' + paperSize + ' (45 Soal)';
    btn40.innerHTML = '<i class="bi bi-file-earmark-pdf me-1"></i> Unduh PDF ' + paperSize + ' (40 Soal)';
    imgEl.src = '/preview-img?kertas=' + paperSize + '&t=' + new Date().getTime();

    if (gradeSelect) {
        gradeSelect.value = paperSize;
    }
}

function toggleGradeMode() {
    const isTabel = document.getElementById('modeTabel') && document.getElementById('modeTabel').checked;
    document.querySelectorAll('.mode-marker-opt').forEach(el => {
        el.style.display = isTabel ? 'none' : '';
    });
    document.querySelectorAll('.mode-tabel-opt').forEach(el => {
        el.style.display = isTabel ? '' : 'none';
    });
}
function updateKeyCount() {
    const el = document.getElementById('answerKeysInput');
    const badge = document.getElementById('keyCountBadge');
    if (!el || !badge) return;
    const raw = (el.value || '').toUpperCase().trim();
    if (!raw) {
        badge.className = 'badge bg-danger';
        badge.textContent = '0 kunci terbaca (Wajib diisi!)';
        return;
    }
    const numberedMatches = raw.match(/\b\d+\s*[:.\-\)=\t ]\s*[A-E]\b/g);
    let count = 0;
    if (numberedMatches && numberedMatches.length >= 2) {
        count = numberedMatches.length;
    } else {
        const letters = raw.replace(/[^A-E]/g, '');
        count = letters.length;
    }
    if (count > 0) {
        badge.className = 'badge bg-success';
        badge.textContent = count + ' kunci terbaca';
    } else {
        badge.className = 'badge bg-danger';
        badge.textContent = '0 kunci terbaca (Periksa format!)';
    }
}

function toggleScoringInput() {
    const mode = document.getElementById('scoringMode');
    const wrap = document.getElementById('poinPerSoalWrap');
    if (!mode || !wrap) return;
    wrap.style.display = (mode.value === 'per_soal') ? '' : 'none';
}

document.addEventListener('DOMContentLoaded', function() {
    toggleGradeMode();
    toggleScoringInput();
    updateKeyCount();
    loadRosterFromServer();
});

// ===== FITUR 3: DAFTAR ABSENSI SISWA (PILIH NAMA 1-KLIK) =====
let cachedRoster = [];

async function loadRosterFromServer() {
    try {
        const resp = await fetch('/api/roster');
        const data = await resp.json();
        if (resp.ok && data.ok) {
            cachedRoster = data.roster || [];
            refreshRosterBadgeAndDatalist();
        }
    } catch (e) {}
}

function refreshRosterBadgeAndDatalist() {
    const badge = document.getElementById('rosterCountBadge');
    if (badge) {
        badge.textContent = cachedRoster.length + ' siswa dimuat';
        badge.className = cachedRoster.length > 0 ? 'badge bg-success ms-2' : 'badge bg-secondary ms-2';
    }
    const dl = document.getElementById('rosterDatalist');
    if (dl) {
        dl.innerHTML = cachedRoster.map(it => `<option value="${escapeHtml(it.nama)}">${escapeHtml(it.kelas ? it.nama + ' (' + it.kelas + ')' : it.nama)}</option>`).join('');
    }
}

async function saveRosterData() {
    const fileEl = document.getElementById('rosterFileInput');
    const textEl = document.getElementById('rosterTextInput');
    const kelasEl = document.getElementById('rosterDefaultKelas');
    const msgEl = document.getElementById('rosterStatusMsg');
    msgEl.textContent = 'Memproses daftar absensi...';
    const fd = new FormData();
    if (fileEl && fileEl.files && fileEl.files.length > 0) {
        fd.append('roster_file', fileEl.files[0]);
    }
    fd.append('roster_text', textEl ? textEl.value : '');
    fd.append('default_kelas', kelasEl ? kelasEl.value : '');
    try {
        const resp = await fetch('/api/roster', { method: 'POST', body: fd });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
            msgEl.className = 'small fw-bold text-danger';
            msgEl.textContent = data.error || 'Gagal membaca absensi.';
            return;
        }
        cachedRoster = data.roster || [];
        refreshRosterBadgeAndDatalist();
        msgEl.className = 'small fw-bold text-success';
        msgEl.textContent = `✓ Berhasil memuat ${cachedRoster.length} nama siswa! Siap dipilih 1-klik di modal Cek/Edit Cepat.`;
    } catch (e) {
        msgEl.className = 'small fw-bold text-danger';
        msgEl.textContent = 'Error: ' + e;
    }
}

async function clearRosterData() {
    try {
        await fetch('/api/roster', { method: 'DELETE' });
        cachedRoster = [];
        refreshRosterBadgeAndDatalist();
        const msgEl = document.getElementById('rosterStatusMsg');
        if (msgEl) {
            msgEl.className = 'small fw-bold text-muted';
            msgEl.textContent = 'Daftar absensi telah dihapus.';
        }
    } catch (e) {}
}

// ===== FITUR 1: MODAL VERIFIKASI + INPUT NAMA, KELAS & NILAI ESSAY =====
let currentVerifyIdx = -1;
let currentVerifyTotalStudents = 0;
let currentVerifyData = null;
let verifyModalInstance = null;

function applyRosterChoice(idxStr) {
    if (idxStr === '') return;
    const item = cachedRoster[parseInt(idxStr, 10)];
    if (!item) return;
    document.getElementById('modalInputNama').value = item.nama || '';
    if (item.kelas) {
        document.getElementById('modalInputKelas').value = item.kelas;
    }
}

function updateCombinedScorePreview() {
    if (!currentVerifyData) return;
    let benar = 0;
    document.querySelectorAll('.verify-ans-select').forEach(sel => {
        const q = sel.getAttribute('data-q');
        const kunci = currentVerifyData.answer_key[q];
        if (kunci && sel.value === kunci) benar++;
    });
    const totalQ = currentVerifyData.total_questions || 30;
    let pgScore = 0;
    if (currentVerifyData.scoring_mode === 'per_soal' && currentVerifyData.points_val) {
        pgScore = Math.round(benar * parseFloat(currentVerifyData.points_val) * 100) / 100;
    } else {
        pgScore = totalQ > 0 ? Math.round((benar / totalQ) * 10000) / 100 : 0;
    }
    const essayVal = parseFloat(document.getElementById('modalInputEssay').value || '0') || 0;
    const combined = Math.round((pgScore + essayVal) * 100) / 100;
    const el = document.getElementById('modalCombinedPreview');
    if (el) {
        el.innerHTML = `Skor PG: <span class="text-primary">${pgScore}</span> (Benar ${benar}/${totalQ}) + Essay: <span class="text-success">${essayVal}</span> = <b class="fs-6 text-dark">Nilai Akhir: ${combined}</b>`;
    }
}

async function openVerifyModal(idx) {
    currentVerifyIdx = idx;
    const statusEl = document.getElementById('modalSaveStatus');
    if (statusEl) statusEl.textContent = '';

    try {
        const resp = await fetch('/get-student-detail/' + idx);
        const data = await resp.json();
        if (!resp.ok || data.error) {
            alert('Gagal memuat detail siswa: ' + (data.error || resp.status));
            return;
        }
        currentVerifyData = data;
        currentVerifyTotalStudents = data.total_students || 1;
        const displayTitle = (data.nama_siswa ? data.nama_siswa + ' [' + data.filename + ']' : data.filename);
        document.getElementById('modalStudentName').textContent = displayTitle;
        document.getElementById('modalStudentIdxLabel').textContent = `Lembar ke-${idx + 1} dari ${currentVerifyTotalStudents}`;

        // Identitas, Nama, Kelas & Essay
        const idImg = document.getElementById('modalIdImg');
        const idLink = document.getElementById('modalIdImgLink');
        idImg.src = data.id_crop_url || '';
        idLink.href = data.id_crop_url || '#';
        idImg.style.display = data.id_crop_url ? '' : 'none';

        document.getElementById('modalInputNama').value = data.nama_siswa || '';
        document.getElementById('modalInputKelas').value = data.kelas || '';
        document.getElementById('modalInputEssay').value = (data.score_essay !== undefined && data.score_essay !== null) ? data.score_essay : 0;

        // Dropdown pilih cepat absensi
        const pickerWrap = document.getElementById('modalRosterPickerWrap');
        const pickerSel = document.getElementById('modalRosterSelect');
        if (cachedRoster.length > 0 && pickerWrap && pickerSel) {
            const usedSet = new Set((data.used_names || []).map(x => String(x).trim().toLowerCase()));
            let optHtml = '<option value="">-- Pilih nama siswa dari absensi (' + cachedRoster.length + ' siswa) --</option>';
            cachedRoster.forEach((it, rIdx) => {
                const isUsed = usedSet.has(String(it.nama || '').trim().toLowerCase());
                const lbl = (isUsed ? '✓ ' : '') + it.nama + (it.kelas ? ' (' + it.kelas + ')' : '');
                const selected = (data.nama_siswa && data.nama_siswa.trim().toLowerCase() === String(it.nama || '').trim().toLowerCase()) ? 'selected' : '';
                optHtml += `<option value="${rIdx}" ${selected}>${escapeHtml(lbl)}</option>`;
            });
            pickerSel.innerHTML = optHtml;
            pickerWrap.style.display = '';
        } else if (pickerWrap) {
            pickerWrap.style.display = 'none';
        }

        // Foto tabel PG & Foto Essay
        document.getElementById('modalTableImg').src = data.table_crop_url || data.annotated_url || '';
        document.getElementById('modalStudentNotes').textContent = data.notes || 'Semua jawaban terbaca jelas.';
        const essayWrap = document.getElementById('modalEssayWrap');
        if (data.essay_crop_url) {
            document.getElementById('modalEssayImg').src = data.essay_crop_url;
            document.getElementById('modalEssayFullLink').href = data.essay_crop_url;
            essayWrap.style.display = '';
        } else {
            essayWrap.style.display = 'none';
        }

        // Grid PG
        const grid = document.getElementById('modalAnswersGrid');
        grid.innerHTML = '';
        const optsList = ['A', 'B', 'C', 'D', 'E', 'KOSONG', 'DOUBLE'];
        for (let q = 1; q <= data.total_questions; q++) {
            const ans = data.answers[String(q)] || 'KOSONG';
            const key = data.answer_key[String(q)] || '-';
            const isMatch = (ans === key);
            const isWarn = (ans === 'DOUBLE' || ans === 'KOSONG');
            const bgClass = isMatch ? 'border-success bg-success-subtle' : (isWarn ? 'border-warning bg-warning-subtle' : 'border-danger bg-danger-subtle');

            const col = document.createElement('div');
            col.className = 'col-6 col-md-4';
            let optionsHtml = optsList.map(o => `<option value="${o}" ${o === ans ? 'selected' : ''}>${o}</option>`).join('');
            col.innerHTML = `
                <div class="p-2 border rounded ${bgClass}">
                    <div class="d-flex justify-content-between small fw-bold mb-1">
                        <span>No. ${q}</span>
                        <span class="text-secondary">Kunci: ${key}</span>
                    </div>
                    <select class="form-select form-select-sm fw-bold verify-ans-select" data-q="${q}" onchange="updateCombinedScorePreview()">
                        ${optionsHtml}
                    </select>
                </div>
            `;
            grid.appendChild(col);
        }

        updateCombinedScorePreview();

        // Tombol navigasi Prev/Next
        const btnPrev = document.getElementById('btnPrevStudent');
        const btnNext = document.getElementById('btnSaveAndNext');
        if (btnPrev) btnPrev.disabled = (idx <= 0);
        if (btnNext) btnNext.disabled = (idx >= currentVerifyTotalStudents - 1);

        const modalEl = document.getElementById('verifyModal');
        verifyModalInstance = bootstrap.Modal.getOrCreateInstance(modalEl);
        verifyModalInstance.show();
    } catch (e) {
        alert('Error memuat modal verifikasi: ' + e);
    }
}

function navigateVerifyStudent(delta) {
    const nextIdx = currentVerifyIdx + delta;
    if (nextIdx >= 0 && nextIdx < currentVerifyTotalStudents) {
        openVerifyModal(nextIdx);
    }
}

async function saveVerifiedAnswers(goNext = false) {
    if (currentVerifyIdx < 0) return;
    const statusEl = document.getElementById('modalSaveStatus');
    statusEl.textContent = 'Menyimpan & menghitung ulang...';

    const updated = {};
    document.querySelectorAll('.verify-ans-select').forEach(sel => {
        updated[sel.getAttribute('data-q')] = sel.value;
    });
    const namaSiswa = (document.getElementById('modalInputNama').value || '').trim();
    const kelasSiswa = (document.getElementById('modalInputKelas').value || '').trim();
    const nilaiEssay = parseFloat(document.getElementById('modalInputEssay').value || '0') || 0;

    try {
        const resp = await fetch('/update-student-answers/' + currentVerifyIdx, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                answers: updated,
                nama_siswa: namaSiswa,
                kelas: kelasSiswa,
                nilai_essay: nilaiEssay
            })
        });
        const data = await resp.json();
        if (!resp.ok || data.error) {
            statusEl.textContent = 'Gagal menyimpan: ' + (data.error || resp.status);
            return;
        }
        // Perbarui tampilan baris tabel langsung di layar
        const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
        setTxt('nama-student-' + currentVerifyIdx, data.nama_siswa || data.filename);
        setTxt('kelas-student-' + currentVerifyIdx, data.kelas || '-');
        setTxt('pg-student-' + currentVerifyIdx, data.score_pg);
        setTxt('essay-student-' + currentVerifyIdx, data.score_essay);
        setTxt('score-student-' + currentVerifyIdx, data.score);
        setTxt('benar-student-' + currentVerifyIdx, data.benar);
        setTxt('salah-student-' + currentVerifyIdx, data.salah);
        setTxt('kosong-student-' + currentVerifyIdx, data.kosong);
        setTxt('ganda-student-' + currentVerifyIdx, data.ganda);
        setTxt('total-student-' + currentVerifyIdx, data.total_label);
        setTxt('note-student-' + currentVerifyIdx, data.notes);
        document.getElementById('modalStudentName').textContent = (data.nama_siswa || data.filename) + ' (Nilai Akhir: ' + data.score + ')';
        statusEl.textContent = `✓ Tersimpan! PG: ${data.score_pg} + Essay: ${data.score_essay} = Akhir: ${data.score} (Excel & Analisis Soal diperbarui).`;

        if (goNext && currentVerifyIdx + 1 < currentVerifyTotalStudents) {
            openVerifyModal(currentVerifyIdx + 1);
        }
    } catch (e) {
        statusEl.textContent = 'Error menyimpan: ' + e;
    }
}

// ===== FITUR 2: MODAL ANALISIS BUTIR SOAL OTOMATIS =====
async function openItemAnalysisModal() {
    try {
        const resp = await fetch('/api/item-analysis');
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
            alert(data.error || 'Belum ada data koreksi untuk dianalisis.');
            return;
        }
        const s = data.summary;
        document.getElementById('analysisSummaryCards').innerHTML = `
            <div class="col-6 col-md-3"><div class="p-2 border rounded bg-light text-center"><div class="small text-muted">Jumlah Siswa</div><div class="fs-5 fw-bold text-dark">${s.total_siswa}</div></div></div>
            <div class="col-6 col-md-3"><div class="p-2 border rounded bg-light text-center"><div class="small text-muted">Rata-rata PG / Akhir</div><div class="fs-5 fw-bold text-primary">${s.avg_pg} / ${s.avg_akhir}</div></div></div>
            <div class="col-6 col-md-3"><div class="p-2 border rounded bg-light text-center"><div class="small text-muted">Tertinggi / Terendah</div><div class="fs-5 fw-bold text-success">${s.max_akhir} / ${s.min_akhir}</div></div></div>
            <div class="col-6 col-md-3"><div class="p-2 border rounded bg-light text-center"><div class="small text-muted">Sebaran Tingkat Soal</div><div class="small fw-bold mt-1"><span class="badge bg-success">${s.mudah_count} Mudah</span> <span class="badge bg-warning text-dark">${s.sedang_count} Sedang</span> <span class="badge bg-danger">${s.sukar_count} Sukar</span></div></div></div>
        `;
        const tbody = document.getElementById('analysisTableBody');
        tbody.innerHTML = (data.items || []).map(it => {
            const catClass = it['Kategori'] === 'Mudah' ? 'bg-success' : (it['Kategori'] === 'Sedang' ? 'bg-warning text-dark' : 'bg-danger');
            return `<tr>
                <td class="fw-bold">${it['No Soal']}</td>
                <td><span class="badge bg-dark">${escapeHtml(it['Kunci'])}</span></td>
                <td class="text-success fw-bold">${it['Benar']}</td>
                <td class="text-danger fw-bold">${it['Salah']}</td>
                <td class="text-muted">${it['Kosong']}</td>
                <td style="color:#9c27b0;">${it['Ganda']}</td>
                <td class="fw-bold">${it['Persentase Benar (%)']}%</td>
                <td>${it['Indeks Kesukaran (P)']}</td>
                <td><span class="badge ${catClass}">${it['Kategori']}</span></td>
                <td>${it['Pilih A']}</td>
                <td>${it['Pilih B']}</td>
                <td>${it['Pilih C']}</td>
                <td>${it['Pilih D']}</td>
                <td>${it['Pilih E']}</td>
            </tr>`;
        }).join('');

        const modalEl = document.getElementById('itemAnalysisModal');
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    } catch (e) {
        alert('Gagal memuat Analisis Butir Soal: ' + e);
    }
}

// ===== ANTREAN OTOMATIS 1-PER-1 DENGAN PROGRESS BAR & KOMPRESI BROWSER =====
let queueCancelled = false;

function cancelQueuedGrading() {
    queueCancelled = true;
    const st = document.getElementById('queueStatusText');
    if (st) st.textContent = 'Menghentikan antrean setelah foto saat ini selesai...';
}

function compressImageInBrowser(file, maxSide) {
    return new Promise((resolve) => {
        try {
            const url = URL.createObjectURL(file);
            const img = new Image();
            img.onload = () => {
                URL.revokeObjectURL(url);
                let w = img.naturalWidth || img.width;
                let h = img.naturalHeight || img.height;
                if (Math.max(w, h) <= maxSide && file.size < 450 * 1024) {
                    resolve(file);
                    return;
                }
                const scale = Math.min(1, maxSide / Math.max(w, h));
                const cw = Math.round(w * scale);
                const ch = Math.round(h * scale);
                const canvas = document.createElement('canvas');
                canvas.width = cw;
                canvas.height = ch;
                const ctx = canvas.getContext('2d');
                ctx.drawImage(img, 0, 0, cw, ch);
                canvas.toBlob((blob) => {
                    if (blob) {
                        resolve(new File([blob], file.name, { type: 'image/jpeg' }));
                    } else {
                        resolve(file);
                    }
                }, 'image/jpeg', 0.88);
            };
            img.onerror = () => {
                URL.revokeObjectURL(url);
                resolve(file);
            };
            img.src = url;
        } catch (e) {
            resolve(file);
        }
    });
}

function escapeHtml(s) {
    return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function appendResultRow(idx0, r) {
    const tbody = document.getElementById('rekapTableBody');
    if (!tbody) return;
    const hasWarn = (r['Ganda'] > 0 || r['Kosong'] > 0 || (r['Catatan Cek'] && r['Catatan Cek'].length > 0));
    const btnEditClass = hasWarn ? 'btn-warning fw-bold' : 'btn-outline-dark';
    const idHtml = r.id_crop_url
        ? `<a href="${r.id_crop_url}" target="_blank"><img src="${r.id_crop_url}" style="max-height:55px; max-width:220px;" class="border rounded" alt="Identitas"></a>`
        : '-';
    let actHtml = '';
    if (r.annotated_url) {
        actHtml += `<button type="button" class="btn btn-sm ${btnEditClass} mb-1 me-1" onclick="openVerifyModal(${idx0})"><i class="bi bi-pencil-square"></i> Cek / Edit Cepat</button>`;
        actHtml += `<a href="${r.annotated_url}" target="_blank" class="btn btn-sm btn-outline-primary mb-1 me-1"><i class="bi bi-eye"></i> Hasil Koreksi</a>`;
    }
    if (r.essay_crop_url) {
        actHtml += `<a href="${r.essay_crop_url}" target="_blank" class="btn btn-sm btn-outline-success mb-1"><i class="bi bi-file-text"></i> Lihat Essay</a>`;
    }
    const errHtml = r['Keterangan'] ? `<div class="small text-danger">${escapeHtml(r['Keterangan'])}</div>` : '';
    const displayName = r['Nama Siswa'] || r['Nama File'];
    const pgScore = (r['Nilai PG'] !== undefined) ? r['Nilai PG'] : r['Nilai Akhir'];
    const essayScore = (r['Nilai Essay'] !== undefined) ? r['Nilai Essay'] : 0;
    const tr = document.createElement('tr');
    tr.id = 'row-student-' + idx0;
    tr.innerHTML = `
        <td>${idx0 + 1}</td>
        <td>
            <div class="fw-bold text-primary" id="nama-student-${idx0}">${escapeHtml(displayName)}</div>
            <div class="small text-muted" style="font-size:0.78rem;">File: ${escapeHtml(r['Nama File'])} &bull; ${escapeHtml(r['Format LJK'] || '')}</div>
            <div class="small text-warning-emphasis" id="note-student-${idx0}">${escapeHtml(r['Catatan Cek'] || '')}</div>
            ${errHtml}
        </td>
        <td class="small fw-bold" id="kelas-student-${idx0}">${escapeHtml(r['Kelas'] || '-')}</td>
        <td><span class="badge bg-info text-dark" id="pg-student-${idx0}">${pgScore}</span></td>
        <td><span class="badge bg-secondary" id="essay-student-${idx0}">${essayScore}</span></td>
        <td><span class="badge bg-primary fs-6" id="score-student-${idx0}">${r['Nilai Akhir']}</span></td>
        <td class="text-success fw-bold" id="benar-student-${idx0}">${r['Benar']}</td>
        <td class="text-danger fw-bold" id="salah-student-${idx0}">${r['Salah']}</td>
        <td class="text-muted fw-bold" id="kosong-student-${idx0}">${r['Kosong']}</td>
        <td class="fw-bold" style="color:#9c27b0;" id="ganda-student-${idx0}">${r['Ganda'] || 0}</td>
        <td class="small text-dark fw-bold" id="total-student-${idx0}">${escapeHtml(r['Total Soal'] || '')}</td>
        <td>${idHtml}</td>
        <td>${actHtml}</td>
    `;
    tbody.appendChild(tr);
}

async function startQueuedGrading(ev) {
    ev.preventDefault();
    const form = document.getElementById('gradeForm');
    const fileInput = document.getElementById('photosInput');
    if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
        alert('Silakan pilih minimal 1 foto LJK terlebih dahulu.');
        return false;
    }

    const files = Array.from(fileInput.files);
    const total = files.length;
    queueCancelled = false;

    const btnStart = document.getElementById('btnStartGrade');
    const btnCancel = document.getElementById('btnCancelQueue');
    const panel = document.getElementById('queueProgressPanel');
    const statusText = document.getElementById('queueStatusText');
    const pctBadge = document.getElementById('queuePercentBadge');
    const bar = document.getElementById('queueProgressBar');
    const subText = document.getElementById('queueSubText');
    const resultsSec = document.getElementById('resultsSection');
    const tbody = document.getElementById('rekapTableBody');
    const liveBadge = document.getElementById('liveCountBadge');

    btnStart.disabled = true;
    btnCancel.style.display = '';
    panel.style.display = '';
    bar.classList.add('progress-bar-animated', 'progress-bar-striped');
    bar.classList.remove('bg-danger');
    bar.classList.add('bg-success');
    bar.style.width = '2%';
    bar.textContent = '0 / ' + total;
    pctBadge.textContent = '0%';
    statusText.textContent = 'Memvalidasi kunci jawaban & membuka sesi antrean...';

    // 1. Inisialisasi sesi batch di server
    const initFd = new FormData(form);
    initFd.delete('photos');
    let initData;
    try {
        const initResp = await fetch('/api/batch-init', { method: 'POST', body: initFd });
        initData = await initResp.json();
        if (!initResp.ok || !initData.ok) {
            alert(initData.error || 'Gagal memulai sesi koreksi.');
            btnStart.disabled = false;
            btnCancel.style.display = 'none';
            panel.style.display = 'none';
            return false;
        }
    } catch (e) {
        alert('Gagal menghubungi server: ' + e);
        btnStart.disabled = false;
        btnCancel.style.display = 'none';
        return false;
    }

    // Siapkan tabel hasil live
    tbody.innerHTML = '';
    resultsSec.style.display = '';
    liveBadge.textContent = '0 / ' + total + ' lembar';

    const ljkMode = initData.ljk_mode || 'tabel';
    const maxSide = (ljkMode === 'tabel') ? 1450 : 1800;
    let doneCount = 0;

    // 2. Proses 1 foto per request secara berurutan (anti-timeout Render!)
    for (let i = 0; i < total; i++) {
        if (queueCancelled) break;
        const origFile = files[i];
        statusText.textContent = `Memproses foto ${i + 1} dari ${total}: ${origFile.name}...`;
        subText.textContent = 'Mengompresi foto ringan di browser lalu mengirim ke server OMR...';

        const uploadFile = await compressImageInBrowser(origFile, maxSide);
        let rowResult = null;
        let lastErr = '';

        // Auto-retry 1x jika jaringan berkedip
        for (let attempt = 0; attempt < 2; attempt++) {
            try {
                const fd = new FormData();
                fd.append('photo', uploadFile, origFile.name);
                const resp = await fetch('/api/grade-one', { method: 'POST', body: fd });
                const data = await resp.json();
                if (resp.ok && data.ok) {
                    rowResult = data;
                    break;
                } else {
                    lastErr = data.error || ('HTTP ' + resp.status);
                }
            } catch (err) {
                lastErr = String(err);
            }
            if (attempt === 0) {
                subText.textContent = `Koneksi berkedip pada ${origFile.name}, mencoba ulang otomatis...`;
                await new Promise(r => setTimeout(r, 900));
            }
        }

        if (rowResult) {
            appendResultRow(rowResult.idx, rowResult.row);
        } else {
            appendResultRow(i, {
                'Nama File': origFile.name,
                'Format LJK': initData.format_label,
                'Nilai Akhir': 0, 'Benar': 0, 'Salah': 0, 'Kosong': 0, 'Ganda': 0,
                'Total Soal': '0/' + initData.total_questions,
                'Keterangan': 'Gagal unggah: ' + lastErr
            });
        }

        doneCount++;
        const pct = Math.round((doneCount / total) * 100);
        bar.style.width = pct + '%';
        bar.textContent = `${doneCount} / ${total}`;
        pctBadge.textContent = pct + '%';
        liveBadge.textContent = `${doneCount} lembar`;
    }

    bar.classList.remove('progress-bar-animated', 'progress-bar-striped');
    btnStart.disabled = false;
    btnCancel.style.display = 'none';
    if (queueCancelled) {
        statusText.textContent = `Antrean dihentikan (${doneCount} dari ${total} foto telah dikoreksi & masuk Excel).`;
    } else {
        statusText.textContent = `✅ Selesai! Seluruh ${doneCount} foto LJK berhasil dikoreksi (${initData.key_count} kunci, ${initData.scoring_info}).`;
        subText.textContent = 'Silakan cek tombol kuning "Cek / Edit Cepat" jika ada catatan Ralat/Ganda, atau langsung klik "Unduh Rekap Excel (.xlsx)".';
    }
    return false;
}
</script>
</body>
</html>
"""

def get_local_ip():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

@app.route("/")
def index():
    import time
    settings = load_settings()
    return render_template_string(
        HTML_TEMPLATE,
        settings=settings,
        timestamp=int(time.time()),
        rekap_results=None,
        local_ip=get_local_ip(),
        active_tab="design",
        last_mode="marker",
        engine_version=ENGINE_VERSION
    )

@app.route("/logo-img/<pos>")
def logo_img(pos):
    settings = load_settings()
    fname = settings.get("logo_kiri_file", "logo_sumsel_clean.png") if pos == "kiri" else settings.get("logo_kanan_file", "logo_ykpp_clean.png")
    fpath = os.path.join(BASE_DIR, fname)
    if os.path.exists(fpath):
        return send_file(fpath)
    return "Logo tidak ditemukan", 404

@app.route("/preview-img")
def preview_img():
    settings = load_settings()
    paper_sz = request.args.get("kertas", settings.get("ukuran_kertas", "A4")).strip().upper()
    if paper_sz not in ["A4", "F4"]:
        paper_sz = "A4"
    specific_preview = os.path.join(BASE_DIR, f"Preview_LJK_SMA_{paper_sz}_45_Soal.png")
    if os.path.exists(specific_preview):
        return send_file(specific_preview, mimetype="image/png")
    preview_path = os.path.join(BASE_DIR, "Preview_LJK_SMA_45_Soal.png")
    if os.path.exists(preview_path):
        return send_file(preview_path, mimetype="image/png")
    return "Preview belum tersedia", 404

@app.route("/id-crop/<filename>")
def view_id_crop(filename):
    crop_path = os.path.join(OUTPUT_FOLDER, "identitas_siswa", filename)
    if os.path.exists(crop_path):
        mime = "image/jpeg" if filename.lower().endswith((".jpg", ".jpeg")) else "image/png"
        return send_file(crop_path, mimetype=mime)
    return "Crop tidak ditemukan", 404

@app.route("/essay-crop/<filename>")
def view_essay_crop(filename):
    crop_path = os.path.join(OUTPUT_FOLDER, "uraian_essay", filename)
    if os.path.exists(crop_path):
        mime = "image/jpeg" if filename.lower().endswith((".jpg", ".jpeg")) else "image/png"
        return send_file(crop_path, mimetype=mime)
    return "Foto essay tidak ditemukan", 404

@app.route("/annotated-img/<filename>")
def view_annotated_img(filename):
    ann_path = os.path.join(OUTPUT_FOLDER, filename)
    if os.path.exists(ann_path):
        mime = "image/jpeg" if filename.lower().endswith((".jpg", ".jpeg")) else "image/png"
        return send_file(ann_path, mimetype=mime)
    return "Gambar koreksi tidak ditemukan", 404

@app.route("/download-preset/<paper_sz>/<int:num_q>")
def download_preset(paper_sz, num_q):
    paper_sz = paper_sz.upper()
    if paper_sz not in ["A4", "F4"]:
        paper_sz = "A4"
    if num_q not in [40, 45]:
        num_q = 45
    settings = load_settings()
    settings["ukuran_kertas"] = paper_sz
    pdf_path = os.path.join(BASE_DIR, f"LJK_SMA_{paper_sz}_{num_q}_Soal.pdf")
    generate_pdf_template(pdf_path, num_questions=num_q, settings=settings, paper_size=paper_sz)
    return send_file(
        pdf_path,
        as_attachment=True,
        download_name=f"LJK_{paper_sz}_{settings['judul_asesmen'].replace(' ', '_')}_{num_q}_Soal.pdf"
    )

@app.route("/save-settings", methods=["POST"])
def save_settings():
    action = request.form.get("action", "generate_45")
    json_path = os.path.join(BASE_DIR, "pengaturan_ljk.json")
    
    if action == "reset_default":
        # Kembalikan logo default jika ada backup
        for default_logo, backup_logo in [
            ("logo_sumsel_clean.png", "default_logo_kiri.png"),
            ("logo_ykpp_clean.png", "default_logo_kanan.png")
        ]:
            b_path = os.path.join(BASE_DIR, backup_logo)
            d_path = os.path.join(BASE_DIR, default_logo)
            if os.path.exists(b_path):
                shutil.copyfile(b_path, d_path)
        settings = DEFAULT_SETTINGS.copy()
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        render_all_previews(settings)
        flash("Seluruh pengaturan Kop, Logo, dan Isi LJK berhasil dikembalikan ke pengaturan awal SMA YKPP Pendopo!", "info")
        return redirect("/")

    settings = load_settings()
    
    # Update field ujian & ukuran kertas
    settings["judul_asesmen"] = request.form.get("judul_asesmen", settings["judul_asesmen"]).strip()
    settings["tahun_pelajaran"] = request.form.get("tahun_pelajaran", settings["tahun_pelajaran"]).strip()
    settings["semester"] = request.form.get("semester", "").strip()
    settings["keterangan_kelas"] = request.form.get("keterangan_kelas", settings["keterangan_kelas"]).strip()
    paper_sz = request.form.get("ukuran_kertas", "A4").strip().upper()
    if paper_sz not in ["A4", "F4"]:
        paper_sz = "A4"
    settings["ukuran_kertas"] = paper_sz
    settings["jumlah_opsi"] = int(request.form.get("jumlah_opsi", 5))

    # Update field Kop Surat
    for field in [
        "nama_yayasan", "singkatan_yayasan", "sk_menkumham", "nama_sekolah",
        "alamat_sekolah", "kontak_sekolah", "akreditasi", "email",
        "label_biodata_1", "label_biodata_2", "label_biodata_3", "label_biodata_4", "label_biodata_5",
        "petunjuk_baris_1", "petunjuk_baris_2"
    ]:
        if field in request.form:
            settings[field] = request.form.get(field, "").strip()

    settings["tampilkan_logo_kiri"] = ("tampilkan_logo_kiri" in request.form)
    settings["tampilkan_logo_kanan"] = ("tampilkan_logo_kanan" in request.form)

    # Cek apakah ada file logo baru yang diunggah
    f_kiri = request.files.get("file_logo_kiri")
    if f_kiri and f_kiri.filename:
        target_kiri = os.path.join(BASE_DIR, "logo_sumsel_clean.png")
        f_kiri.save(target_kiri)
        settings["logo_kiri_file"] = "logo_sumsel_clean.png"

    f_kanan = request.files.get("file_logo_kanan")
    if f_kanan and f_kanan.filename:
        target_kanan = os.path.join(BASE_DIR, "logo_ykpp_clean.png")
        f_kanan.save(target_kanan)
        settings["logo_kanan_file"] = "logo_ykpp_clean.png"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)

    render_all_previews(settings)

    if action == "preview_only":
        flash("Perubahan Kop, Logo, dan Isi LJK berhasil disimpan dan pratinjau telah diperbarui!", "success")
        return redirect("/")

    num_q = 40 if action == "generate_40" else 45
    pdf_specific = os.path.join(BASE_DIR, f"LJK_SMA_{paper_sz}_{num_q}_Soal.pdf")
    generate_pdf_template(pdf_specific, num_questions=num_q, settings=settings, paper_size=paper_sz)

    return send_file(
        pdf_specific,
        as_attachment=True,
        download_name=f"LJK_{paper_sz}_{settings['nama_sekolah'].replace(' ', '_')}_{num_q}_Soal.pdf"
    )

def parse_answer_keys_flexible(raw_keys):
    """
    Parser kunci jawaban fleksibel yang mendukung SEMUA gaya penulisan guru:
    1. Bernomor: '1. E', '1:E', '1) E', '1-E', '1=E', '1 E', atau copy-paste tabel Excel/Word ('1\\tE')
    2. Berurutan: 'E B D B...', 'E,B,D,B...', per baris, maupun rapat tanpa spasi ('EBDBB...')
    """
    answer_key = {}
    if not raw_keys:
        return answer_key

    text = raw_keys.upper().strip()

    # Pola 1: Pasangan Nomor + Pemisah + Huruf A-E (misal: 1. E, 1:E, 1) E, 1-E, 1=E, 1\tE, 1 E)
    numbered = re.findall(r'(?<!\d)(\d{1,3})\s*[:.\-\)=\t ]+\s*([A-E])(?![A-Z0-9])', text)
    if numbered:
        for num_str, ans in numbered:
            q_num = int(num_str)
            if 1 <= q_num <= 200:
                answer_key[q_num] = ans
        if answer_key:
            return answer_key

    # Pola 2: Tanpa nomor — dipisah spasi/koma/baris ATAU diketik rapat tanpa spasi (misal 'EBDBBDAE...')
    tokens = [t for t in re.split(r'[\s,;|\t]+', text) if t]
    if len(tokens) == 1 and re.fullmatch(r'[A-E]+', tokens[0]):
        for idx, ch in enumerate(tokens[0], 1):
            answer_key[idx] = ch
        return answer_key

    q_idx = 1
    for tok in tokens:
        if len(tok) == 1 and tok in ("A", "B", "C", "D", "E"):
            answer_key[q_idx] = tok
            q_idx += 1
        elif re.fullmatch(r'[A-E]{2,}', tok):
            for ch in tok:
                answer_key[q_idx] = ch
                q_idx += 1

    return answer_key


def load_image_exif_safe(path):
    """Membaca gambar dengan normalisasi orientasi EXIF agar 100% identik di Windows, Linux, dan HP."""
    try:
        pil_img = Image.open(path)
        pil_img = ImageOps.exif_transpose(pil_img)
        if pil_img.mode != "RGB":
            pil_img = pil_img.convert("RGB")
        rgb = np.array(pil_img)
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except Exception:
        return cv2.imread(path)


@app.route("/grade-batch", methods=["POST"])
def grade_batch():
    ljk_mode = request.form.get("ljk_mode", "marker").strip().lower()
    paper_sz = request.form.get("paper_size", "A4").strip().upper()
    if paper_sz not in ["A4", "F4"]:
        paper_sz = "A4"
    num_questions = int(request.form.get("num_questions", 45))
    table_questions = int(request.form.get("table_questions", 30))
    num_tables = int(request.form.get("num_tables", 2))
    table_options = int(request.form.get("table_options", 5))
    scoring_mode = request.form.get("scoring_mode", "per_soal").strip()
    sensitivity = request.form.get("sensitivity", "high").strip().lower()
    if sensitivity not in ["high", "normal", "strict"]:
        sensitivity = "high"
    raw_points = request.form.get("points_per_question", "2").strip()
    try:
        points_val = float(raw_points) if scoring_mode == "per_soal" else None
    except ValueError:
        points_val = 2.0
    raw_keys = request.form.get("answer_keys", "").strip()
    files = request.files.getlist("photos")

    answer_key = parse_answer_keys_flexible(raw_keys)

    if not answer_key:
        flash(
            "PERHATIAN: Kunci jawaban kosong atau tidak terbaca! "
            "Masukkan kunci jawaban (contoh: 1. E, 2. B, 3. D atau EBDBBDAE...) agar nilai dan Benar/Salah dapat dihitung.",
            "danger"
        )
        settings = load_settings()
        import time
        return render_template_string(
            HTML_TEMPLATE,
            settings=settings,
            timestamp=int(time.time()),
            rekap_results=None,
            local_ip=get_local_ip(),
            active_tab="grade",
            last_mode=ljk_mode,
            last_answer_keys=raw_keys,
            last_scoring_mode=scoring_mode,
            last_points=raw_points,
            engine_version=ENGINE_VERSION
        )

    config = None
    if ljk_mode == "marker":
        config_file = os.path.join(BASE_DIR, f"LJK_SMA_{paper_sz}_{num_questions}_Soal_config.json")
        if not os.path.exists(config_file):
            generate_pdf_template(
                os.path.join(BASE_DIR, f"LJK_SMA_{paper_sz}_{num_questions}_Soal.pdf"),
                num_questions=num_questions,
                paper_size=paper_sz
            )
        config = load_template_config(config_file)
        active_total_q = num_questions
        format_label = f"4-Marker {paper_sz}"
    else:
        active_total_q = table_questions
        format_label = f"Tabel {table_questions} PG ({num_tables} Kolom)"

    crop_dir = os.path.join(OUTPUT_FOLDER, "identitas_siswa")
    essay_dir = os.path.join(OUTPUT_FOLDER, "uraian_essay")
    os.makedirs(crop_dir, exist_ok=True)
    os.makedirs(essay_dir, exist_ok=True)

    rekap_data = []
    import time
    run_ts = int(time.time())

    for idx, f in enumerate(files, 1):
        if not f.filename:
            continue
        safe_base = re.sub(r'[^a-zA-Z0-9_\-]', '_', os.path.splitext(f.filename)[0])
        ext_orig = os.path.splitext(f.filename)[1] or ".jpg"
        unique_prefix = f"{run_ts}_{idx:02d}_{safe_base}"
        save_path = os.path.join(UPLOAD_FOLDER, f"{unique_prefix}{ext_orig}")
        f.save(save_path)

        try:
            image = load_image_exif_safe(save_path)
            if image is None:
                raise ValueError("File gambar tidak dapat dibaca.")

            # Auto-resize foto kamera HP beresolusi tinggi agar hemat RAM & 5x lebih cepat di server cloud
            max_side = 1400 if ljk_mode == "tabel" else 1800
            ih, iw = image.shape[:2]
            if max(ih, iw) > max_side:
                sc = max_side / float(max(ih, iw))
                image = cv2.resize(image, (int(iw * sc), int(ih * sc)), interpolation=cv2.INTER_AREA)

            if ljk_mode == "tabel":
                result = grade_table_exam(
                    image,
                    answer_key,
                    total_questions=table_questions,
                    num_tables=num_tables,
                    num_options=table_options,
                    points_per_question=points_val,
                    sensitivity=sensitivity
                )
            else:
                marker_thresh = 0.12 if sensitivity == "high" else (0.20 if sensitivity == "strict" else 0.16)
                markers = find_corner_markers(image)
                warped = calibrate_and_warp(image, markers, config, target_width=1240)
                result = grade_exam(warped, config, answer_key, threshold_cross=marker_thresh, points_per_question=points_val)

            id_crop_name = f"id_{unique_prefix}.jpg"
            cv2.imwrite(os.path.join(crop_dir, id_crop_name), result["identity_crop"], [cv2.IMWRITE_JPEG_QUALITY, 82])

            ann_name = f"hasil_{unique_prefix}.jpg"
            cv2.imwrite(os.path.join(OUTPUT_FOLDER, ann_name), result["annotated_image"], [cv2.IMWRITE_JPEG_QUALITY, 82])

            essay_url = None
            if "essay_crop" in result and result["essay_crop"] is not None and result["essay_crop"].size > 0:
                essay_name = f"essay_{unique_prefix}.jpg"
                cv2.imwrite(os.path.join(essay_dir, essay_name), result["essay_crop"], [cv2.IMWRITE_JPEG_QUALITY, 82])
                essay_url = f"/essay-crop/{essay_name}"

            table_crop_url = None
            if "table_crop" in result and result["table_crop"] is not None and result["table_crop"].size > 0:
                tbl_name = f"tbl_{unique_prefix}.jpg"
                cv2.imwrite(os.path.join(OUTPUT_FOLDER, tbl_name), result["table_crop"], [cv2.IMWRITE_JPEG_QUALITY, 88])
                table_crop_url = f"/annotated-img/{tbl_name}"

            ganda_nums = [str(q) for q in range(1, active_total_q + 1) if result["jawaban_siswa"].get(q) == "DOUBLE"]
            kosong_nums = [str(q) for q in range(1, active_total_q + 1) if result["jawaban_siswa"].get(q) == "KOSONG"]
            low_conf_nums = [str(q) for q in result.get("low_confidence_qs", []) if str(q) not in ganda_nums and str(q) not in kosong_nums]
            ralat_list = result.get("cancelled_info", [])
            catatan_parts = []
            if ralat_list:
                catatan_parts.append("Ralat (=): " + ", ".join(ralat_list[:5]) + ("..." if len(ralat_list) > 5 else ""))
            if ganda_nums:
                catatan_parts.append("Ganda: No." + ",".join(ganda_nums))
            if kosong_nums:
                catatan_parts.append("Kosong: No." + ",".join(kosong_nums[:8]) + ("..." if len(kosong_nums) > 8 else ""))
            if low_conf_nums:
                catatan_parts.append("Cek Tipis: No." + ",".join(low_conf_nums[:6]))
            total_checked = result["benar"] + result["salah"] + result["kosong"] + result["ganda"]

            row = {
                "No": idx,
                "Nama Siswa": "",
                "Kelas": "",
                "Nama File": f.filename,
                "Format LJK": format_label,
                "Nilai PG": result["score"],
                "Nilai Essay": 0.0,
                "Nilai Akhir": result["score"],
                "Benar": result["benar"],
                "Salah": result["salah"],
                "Kosong": result["kosong"],
                "Ganda": result["ganda"],
                "Total Soal": f"{total_checked}/{active_total_q}",
                "Catatan Cek": " | ".join(catatan_parts),
                "id_crop_url": f"/id-crop/{id_crop_name}",
                "annotated_url": f"/annotated-img/{ann_name}",
                "table_crop_url": table_crop_url,
                "essay_crop_url": essay_url,
                "_raw_answers": {str(q): result["jawaban_siswa"].get(q, "KOSONG") for q in range(1, active_total_q + 1)}
            }
            for q_num in range(1, active_total_q + 1):
                ans = result["jawaban_siswa"].get(q_num, "-")
                st = "V" if result["detail"].get(q_num, {}).get("status") else "X"
                row[f"No_{q_num:02d}"] = f"{ans} ({st})"
            rekap_data.append(row)

            # Bebaskan memori segera setelah selesai memproses 1 foto (cegah OOM 502 pada batch besar)
            del image, result
            gc.collect()
        except Exception as e:
            rekap_data.append({
                "No": idx,
                "Nama Siswa": "",
                "Kelas": "",
                "Nama File": f.filename,
                "Format LJK": format_label,
                "Nilai PG": 0.0,
                "Nilai Essay": 0.0,
                "Nilai Akhir": 0.0,
                "Benar": 0,
                "Salah": 0,
                "Kosong": 0,
                "Ganda": 0,
                "Total Soal": f"0/{active_total_q}",
                "Catatan Cek": "",
                "Keterangan": str(e),
                "_raw_answers": {}
            })

    if rekap_data:
        _save_batch_state_and_excel(rekap_data, answer_key, active_total_q, scoring_mode, points_val)

    scoring_info = f"{raw_points} poin/soal" if scoring_mode == "per_soal" else "skala 0-100"
    flash(f"Berhasil mengoreksi {len(rekap_data)} lembar ujian ({format_label}, {len(answer_key)} kunci, {scoring_info})!", "success")
    settings = load_settings()
    import time
    return render_template_string(
        HTML_TEMPLATE,
        settings=settings,
        timestamp=int(time.time()),
        rekap_results=rekap_data,
        local_ip=get_local_ip(),
        active_tab="grade",
        last_mode=ljk_mode,
        last_answer_keys=raw_keys,
        last_scoring_mode=scoring_mode,
        last_points=raw_points,
        last_sensitivity=sensitivity,
        engine_version=ENGINE_VERSION
    )

def _compute_item_analysis(rekap_data, answer_key, total_q):
    """Menghitung Analisis Butir Soal otomatis (per nomor soal + ringkasan kelas)."""
    valid_students = [st for st in rekap_data if isinstance(st.get("_raw_answers"), dict) and len(st.get("_raw_answers")) > 0]
    n_students = len(valid_students)
    items = []
    mudah_c = sedang_c = sukar_c = 0

    for q in range(1, int(total_q) + 1):
        qs = str(q)
        kunci = str(answer_key.get(q) or answer_key.get(qs) or "-").upper()
        benar = salah = kosong = ganda = 0
        dist = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0}
        for st in valid_students:
            ans = str(st["_raw_answers"].get(qs, "KOSONG")).upper().strip()
            if ans in dist:
                dist[ans] += 1
            if ans == "KOSONG":
                kosong += 1
            elif ans == "DOUBLE":
                ganda += 1
            elif kunci != "-" and ans == kunci:
                benar += 1
            else:
                salah += 1

        p_idx = round(benar / float(n_students), 2) if n_students > 0 else 0.0
        pct = round((benar / float(n_students)) * 100.0, 1) if n_students > 0 else 0.0
        if p_idx > 0.70:
            kat = "Mudah"
            mudah_c += 1
        elif p_idx >= 0.30:
            kat = "Sedang"
            sedang_c += 1
        else:
            kat = "Sukar"
            sukar_c += 1

        items.append({
            "No Soal": q,
            "Kunci": kunci,
            "Jml Siswa": n_students,
            "Benar": benar,
            "Salah": salah,
            "Kosong": kosong,
            "Ganda": ganda,
            "Persentase Benar (%)": pct,
            "Indeks Kesukaran (P)": p_idx,
            "Kategori": kat,
            "Pilih A": dist["A"],
            "Pilih B": dist["B"],
            "Pilih C": dist["C"],
            "Pilih D": dist["D"],
            "Pilih E": dist["E"]
        })

    pg_vals = [float(st.get("Nilai PG", st.get("Nilai Akhir", 0)) or 0) for st in rekap_data]
    essay_vals = [float(st.get("Nilai Essay", 0) or 0) for st in rekap_data]
    akhir_vals = [float(st.get("Nilai Akhir", 0) or 0) for st in rekap_data]
    summary = {
        "total_siswa": len(rekap_data),
        "avg_pg": round(sum(pg_vals) / len(pg_vals), 2) if pg_vals else 0.0,
        "avg_essay": round(sum(essay_vals) / len(essay_vals), 2) if essay_vals else 0.0,
        "avg_akhir": round(sum(akhir_vals) / len(akhir_vals), 2) if akhir_vals else 0.0,
        "max_akhir": round(max(akhir_vals), 2) if akhir_vals else 0.0,
        "min_akhir": round(min(akhir_vals), 2) if akhir_vals else 0.0,
        "mudah_count": mudah_c,
        "sedang_count": sedang_c,
        "sukar_count": sukar_c
    }
    return items, summary


def _save_batch_state_and_excel(rekap_data, answer_key, total_q, scoring_mode, points_val, extra_meta=None):
    """Menyimpan state batch ke JSON & menulis ulang Excel 2 Sheet (Rekap Nilai Siswa + Analisis Butir Soal)."""
    state = {
        "total_questions": total_q,
        "scoring_mode": scoring_mode,
        "points_val": points_val,
        "answer_key": {str(k): v for k, v in answer_key.items()},
        "students": rekap_data
    }
    if extra_meta:
        state.update(extra_meta)
    with open(BATCH_STATE_FILE, "w", encoding="utf-8") as sf:
        json.dump(state, sf, indent=2)

    if rekap_data:
        df = pd.DataFrame(rekap_data)
        drop_cols = [c for c in ["id_crop_url", "annotated_url", "table_crop_url", "essay_crop_url", "_raw_answers"] if c in df.columns]
        if drop_cols:
            df = df.drop(columns=drop_cols)

        # Pastikan urutan kolom rapi untuk rapor guru
        front_cols = [
            "No", "Nama Siswa", "Kelas", "Nama File", "Format LJK",
            "Nilai PG", "Nilai Essay", "Nilai Akhir",
            "Benar", "Salah", "Kosong", "Ganda", "Total Soal", "Catatan Cek"
        ]
        for fc in ["Nama Siswa", "Kelas", "Nilai PG", "Nilai Essay"]:
            if fc not in df.columns:
                df[fc] = "" if fc in ("Nama Siswa", "Kelas") else (df["Nilai Akhir"] if fc == "Nilai PG" else 0.0)
        ordered = [c for c in front_cols if c in df.columns] + [c for c in df.columns if c not in front_cols]
        df = df[ordered]

        items_list, summary = _compute_item_analysis(rekap_data, answer_key, total_q)
        df_analysis = pd.DataFrame(items_list)

        excel_path = os.path.join(OUTPUT_FOLDER, "REKAP_NILAI_UJIAN.xlsx")
        with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="Rekap Nilai Siswa", index=False)
            df_analysis.to_excel(writer, sheet_name="Analisis Butir Soal", index=False)

            try:
                from openpyxl.styles import Font, PatternFill, Alignment
                hdr_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
                hdr_font = Font(bold=True, color="FFFFFF")
                for ws in (writer.sheets["Rekap Nilai Siswa"], writer.sheets["Analisis Butir Soal"]):
                    for cell in ws[1]:
                        cell.fill = hdr_fill
                        cell.font = hdr_font
                        cell.alignment = Alignment(horizontal="center", vertical="center")
                    for col_cells in ws.columns:
                        col_letter = col_cells[0].column_letter
                        max_len = max((len(str(c.value or "")) for c in col_cells), default=8)
                        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 9), 34)

                # Warnai kategori Mudah/Sedang/Sukar + tambahkan blok Ringkasan Kelas di Sheet 2
                ws2 = writer.sheets["Analisis Butir Soal"]
                fill_mudah = PatternFill(start_color="D1E7DD", end_color="D1E7DD", fill_type="solid")
                fill_sedang = PatternFill(start_color="FFF3CD", end_color="FFF3CD", fill_type="solid")
                fill_sukar = PatternFill(start_color="F8D7DA", end_color="F8D7DA", fill_type="solid")
                kat_col_idx = list(df_analysis.columns).index("Kategori") + 1 if "Kategori" in df_analysis.columns else None
                if kat_col_idx:
                    for r_i in range(2, len(df_analysis) + 2):
                        c = ws2.cell(row=r_i, column=kat_col_idx)
                        if c.value == "Mudah":
                            c.fill = fill_mudah
                        elif c.value == "Sedang":
                            c.fill = fill_sedang
                        elif c.value == "Sukar":
                            c.fill = fill_sukar

                start_row = len(df_analysis) + 4
                ws2.cell(row=start_row, column=1, value="RINGKASAN STATISTIK KELAS").font = Font(bold=True)
                stats_rows = [
                    ("Jumlah Lembar Dikoreksi", summary["total_siswa"]),
                    ("Rata-rata Nilai PG", summary["avg_pg"]),
                    ("Rata-rata Nilai Essay", summary["avg_essay"]),
                    ("Rata-rata Nilai Akhir (PG + Essay)", summary["avg_akhir"]),
                    ("Nilai Akhir Tertinggi", summary["max_akhir"]),
                    ("Nilai Akhir Terendah", summary["min_akhir"]),
                    ("Sebaran Soal (Mudah / Sedang / Sukar)", f"{summary['mudah_count']} / {summary['sedang_count']} / {summary['sukar_count']}")
                ]
                for offset, (lbl, val) in enumerate(stats_rows, 1):
                    ws2.cell(row=start_row + offset, column=1, value=lbl).font = Font(bold=True)
                    ws2.cell(row=start_row + offset, column=2, value=val)
            except Exception:
                pass


def _grade_single_file_to_row(f, idx, run_ts, ljk_mode, paper_sz, active_total_q, format_label, config, table_questions, num_tables, table_options, answer_key, points_val, sensitivity, crop_dir, essay_dir):
    """Helper inti mengoreksi 1 file foto LJK menjadi 1 dict baris rekap + membersihkan RAM."""
    safe_base = re.sub(r'[^a-zA-Z0-9_\-]', '_', os.path.splitext(f.filename)[0])
    ext_orig = os.path.splitext(f.filename)[1] or ".jpg"
    unique_prefix = f"{run_ts}_{idx:03d}_{safe_base}"
    save_path = os.path.join(UPLOAD_FOLDER, f"{unique_prefix}{ext_orig}")
    f.save(save_path)

    try:
        image = load_image_exif_safe(save_path)
        if image is None:
            raise ValueError("File gambar tidak dapat dibaca.")

        max_side = 1400 if ljk_mode == "tabel" else 1800
        ih, iw = image.shape[:2]
        if max(ih, iw) > max_side:
            sc = max_side / float(max(ih, iw))
            image = cv2.resize(image, (int(iw * sc), int(ih * sc)), interpolation=cv2.INTER_AREA)

        if ljk_mode == "tabel":
            result = grade_table_exam(
                image,
                answer_key,
                total_questions=table_questions,
                num_tables=num_tables,
                num_options=table_options,
                points_per_question=points_val,
                sensitivity=sensitivity
            )
        else:
            marker_thresh = 0.12 if sensitivity == "high" else (0.20 if sensitivity == "strict" else 0.16)
            markers = find_corner_markers(image)
            warped = calibrate_and_warp(image, markers, config, target_width=1240)
            result = grade_exam(warped, config, answer_key, threshold_cross=marker_thresh, points_per_question=points_val)

        id_crop_name = f"id_{unique_prefix}.jpg"
        cv2.imwrite(os.path.join(crop_dir, id_crop_name), result["identity_crop"], [cv2.IMWRITE_JPEG_QUALITY, 82])

        ann_name = f"hasil_{unique_prefix}.jpg"
        cv2.imwrite(os.path.join(OUTPUT_FOLDER, ann_name), result["annotated_image"], [cv2.IMWRITE_JPEG_QUALITY, 82])

        essay_url = None
        if "essay_crop" in result and result["essay_crop"] is not None and result["essay_crop"].size > 0:
            essay_name = f"essay_{unique_prefix}.jpg"
            cv2.imwrite(os.path.join(essay_dir, essay_name), result["essay_crop"], [cv2.IMWRITE_JPEG_QUALITY, 82])
            essay_url = f"/essay-crop/{essay_name}"

        table_crop_url = None
        if "table_crop" in result and result["table_crop"] is not None and result["table_crop"].size > 0:
            tbl_name = f"tbl_{unique_prefix}.jpg"
            cv2.imwrite(os.path.join(OUTPUT_FOLDER, tbl_name), result["table_crop"], [cv2.IMWRITE_JPEG_QUALITY, 88])
            table_crop_url = f"/annotated-img/{tbl_name}"

        ganda_nums = [str(q) for q in range(1, active_total_q + 1) if result["jawaban_siswa"].get(q) == "DOUBLE"]
        kosong_nums = [str(q) for q in range(1, active_total_q + 1) if result["jawaban_siswa"].get(q) == "KOSONG"]
        low_conf_nums = [str(q) for q in result.get("low_confidence_qs", []) if str(q) not in ganda_nums and str(q) not in kosong_nums]
        ralat_list = result.get("cancelled_info", [])
        catatan_parts = []
        if ralat_list:
            catatan_parts.append("Ralat (=): " + ", ".join(ralat_list[:5]) + ("..." if len(ralat_list) > 5 else ""))
        if ganda_nums:
            catatan_parts.append("Ganda: No." + ",".join(ganda_nums))
        if kosong_nums:
            catatan_parts.append("Kosong: No." + ",".join(kosong_nums[:8]) + ("..." if len(kosong_nums) > 8 else ""))
        if low_conf_nums:
            catatan_parts.append("Cek Tipis: No." + ",".join(low_conf_nums[:6]))
        total_checked = result["benar"] + result["salah"] + result["kosong"] + result["ganda"]

        row = {
            "No": idx,
            "Nama Siswa": "",
            "Kelas": "",
            "Nama File": f.filename,
            "Format LJK": format_label,
            "Nilai PG": result["score"],
            "Nilai Essay": 0.0,
            "Nilai Akhir": result["score"],
            "Benar": result["benar"],
            "Salah": result["salah"],
            "Kosong": result["kosong"],
            "Ganda": result["ganda"],
            "Total Soal": f"{total_checked}/{active_total_q}",
            "Catatan Cek": " | ".join(catatan_parts),
            "id_crop_url": f"/id-crop/{id_crop_name}",
            "annotated_url": f"/annotated-img/{ann_name}",
            "table_crop_url": table_crop_url,
            "essay_crop_url": essay_url,
            "_raw_answers": {str(q): result["jawaban_siswa"].get(q, "KOSONG") for q in range(1, active_total_q + 1)}
        }
        for q_num in range(1, active_total_q + 1):
            ans = result["jawaban_siswa"].get(q_num, "-")
            st = "V" if result["detail"].get(q_num, {}).get("status") else "X"
            row[f"No_{q_num:02d}"] = f"{ans} ({st})"

        del image, result
        gc.collect()
        return row
    except Exception as e:
        gc.collect()
        return {
            "No": idx,
            "Nama Siswa": "",
            "Kelas": "",
            "Nama File": f.filename,
            "Format LJK": format_label,
            "Nilai PG": 0.0,
            "Nilai Essay": 0.0,
            "Nilai Akhir": 0.0,
            "Benar": 0,
            "Salah": 0,
            "Kosong": 0,
            "Ganda": 0,
            "Total Soal": f"0/{active_total_q}",
            "Catatan Cek": "",
            "Keterangan": str(e),
            "_raw_answers": {}
        }


@app.route("/api/batch-init", methods=["POST"])
def api_batch_init():
    """Memulai sesi antrean koreksi 1-per-1 (anti-timeout Render untuk ratusan foto)."""
    import time
    ljk_mode = request.form.get("ljk_mode", "marker").strip().lower()
    paper_sz = request.form.get("paper_size", "A4").strip().upper()
    if paper_sz not in ["A4", "F4"]:
        paper_sz = "A4"
    num_questions = int(request.form.get("num_questions", 45))
    table_questions = int(request.form.get("table_questions", 30))
    num_tables = int(request.form.get("num_tables", 2))
    table_options = int(request.form.get("table_options", 5))
    scoring_mode = request.form.get("scoring_mode", "per_soal").strip()
    sensitivity = request.form.get("sensitivity", "high").strip().lower()
    if sensitivity not in ["high", "normal", "strict"]:
        sensitivity = "high"
    raw_points = request.form.get("points_per_question", "2").strip()
    try:
        points_val = float(raw_points) if scoring_mode == "per_soal" else None
    except ValueError:
        points_val = 2.0
    raw_keys = request.form.get("answer_keys", "").strip()

    answer_key = parse_answer_keys_flexible(raw_keys)
    if not answer_key:
        return jsonify({
            "ok": False,
            "error": "Kunci jawaban kosong atau format tidak terbaca! Masukkan kunci jawaban (misal: 1. E, 2. B atau EBDBBD...)."
        }), 400

    if ljk_mode == "marker":
        config_file = os.path.join(BASE_DIR, f"LJK_SMA_{paper_sz}_{num_questions}_Soal_config.json")
        if not os.path.exists(config_file):
            generate_pdf_template(
                os.path.join(BASE_DIR, f"LJK_SMA_{paper_sz}_{num_questions}_Soal.pdf"),
                num_questions=num_questions,
                paper_size=paper_sz
            )
        active_total_q = num_questions
        format_label = f"4-Marker {paper_sz}"
    else:
        active_total_q = table_questions
        format_label = f"Tabel {table_questions} PG ({num_tables} Kolom)"

    os.makedirs(os.path.join(OUTPUT_FOLDER, "identitas_siswa"), exist_ok=True)
    os.makedirs(os.path.join(OUTPUT_FOLDER, "uraian_essay"), exist_ok=True)

    run_ts = int(time.time())
    _save_batch_state_and_excel(
        [], answer_key, active_total_q, scoring_mode, points_val,
        extra_meta={
            "run_ts": run_ts,
            "ljk_mode": ljk_mode,
            "paper_sz": paper_sz,
            "num_questions": num_questions,
            "table_questions": table_questions,
            "num_tables": num_tables,
            "table_options": table_options,
            "sensitivity": sensitivity,
            "format_label": format_label
        }
    )

    scoring_info = f"{raw_points} poin/soal" if scoring_mode == "per_soal" else "skala 0-100"
    return jsonify({
        "ok": True,
        "ljk_mode": ljk_mode,
        "key_count": len(answer_key),
        "total_questions": active_total_q,
        "format_label": format_label,
        "scoring_info": scoring_info
    })


@app.route("/api/grade-one", methods=["POST"])
def api_grade_one():
    """Memproses tepat 1 foto LJK dari antrean browser dan langsung memperbarui Excel."""
    if not os.path.exists(BATCH_STATE_FILE):
        return jsonify({"ok": False, "error": "Sesi antrean belum dimulai."}), 400
    f = request.files.get("photo")
    if not f or not f.filename:
        return jsonify({"ok": False, "error": "File foto tidak ditemukan."}), 400

    with open(BATCH_STATE_FILE, "r", encoding="utf-8") as sf:
        state = json.load(sf)

    students = state.get("students", [])
    idx = len(students) + 1
    ljk_mode = state.get("ljk_mode", "tabel")
    paper_sz = state.get("paper_sz", "A4")
    num_questions = int(state.get("num_questions", 45))
    table_questions = int(state.get("table_questions", 30))
    num_tables = int(state.get("num_tables", 2))
    table_options = int(state.get("table_options", 5))
    active_total_q = int(state.get("total_questions", 30))
    format_label = state.get("format_label", f"Tabel {active_total_q} PG")
    scoring_mode = state.get("scoring_mode", "per_soal")
    points_val = state.get("points_val")
    sensitivity = state.get("sensitivity", "high")
    run_ts = int(state.get("run_ts", 0))
    answer_key = {int(k): v for k, v in state.get("answer_key", {}).items()}

    config = None
    if ljk_mode == "marker":
        config_file = os.path.join(BASE_DIR, f"LJK_SMA_{paper_sz}_{num_questions}_Soal_config.json")
        config = load_template_config(config_file)

    crop_dir = os.path.join(OUTPUT_FOLDER, "identitas_siswa")
    essay_dir = os.path.join(OUTPUT_FOLDER, "uraian_essay")
    os.makedirs(crop_dir, exist_ok=True)
    os.makedirs(essay_dir, exist_ok=True)

    row = _grade_single_file_to_row(
        f, idx, run_ts, ljk_mode, paper_sz, active_total_q, format_label,
        config, table_questions, num_tables, table_options,
        answer_key, points_val, sensitivity, crop_dir, essay_dir
    )

    students.append(row)
    extra_meta = {k: v for k, v in state.items() if k not in ("students", "answer_key", "total_questions", "scoring_mode", "points_val")}
    _save_batch_state_and_excel(students, answer_key, active_total_q, scoring_mode, points_val, extra_meta=extra_meta)

    public_row = {k: v for k, v in row.items() if k != "_raw_answers"}
    return jsonify({"ok": True, "idx": idx - 1, "row": public_row})


# ===== API DAFTAR ABSENSI SISWA (FITUR 3) =====
def _load_roster():
    if os.path.exists(ROSTER_FILE):
        try:
            with open(ROSTER_FILE, "r", encoding="utf-8") as rf:
                data = json.load(rf)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
    return []


def _parse_roster_text(raw_text, default_kelas=""):
    items = []
    for line in (raw_text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        # Pisahkan tab, koma, atau titik koma
        if "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
        elif ";" in line:
            parts = [p.strip() for p in line.split(";") if p.strip()]
        elif "," in line:
            parts = [p.strip() for p in line.split(",") if p.strip()]
        else:
            parts = [line]

        # Hapus kolom nomor urut / NISN di depan jika ada
        while len(parts) > 1 and re.fullmatch(r"\d+[.)]?", parts[0]):
            parts.pop(0)
        nama = re.sub(r"^\d+\s*[.)\-]\s*", "", parts[0]).strip()
        if not nama or nama.lower() in ("nama", "nama siswa", "nama peserta", "no"):
            continue
        kelas = parts[1].strip() if len(parts) > 1 else default_kelas
        items.append({"nama": nama, "kelas": kelas or default_kelas})
    return items


def _parse_roster_file(file_storage, default_kelas=""):
    fname = (file_storage.filename or "").lower()
    raw_bytes = file_storage.read()
    if fname.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(raw_bytes))
    else:
        df = pd.read_excel(io.BytesIO(raw_bytes))
    if df is None or df.empty:
        return []

    cols = list(df.columns)
    nama_col = None
    kelas_col = None
    for c in cols:
        cl = str(c).strip().lower()
        if nama_col is None and ("nama" in cl or "peserta" in cl or "siswa" in cl):
            nama_col = c
        if kelas_col is None and ("kelas" in cl or "rombel" in cl):
            kelas_col = c

    if nama_col is None:
        # Fallback: pilih kolom pertama yang sebagian besar berisi huruf
        for c in cols:
            sample_vals = df[c].dropna().astype(str).head(10).tolist()
            if sample_vals and any(re.search(r"[A-Za-z]{2,}", v) for v in sample_vals):
                nama_col = c
                break
    if nama_col is None:
        return []

    items = []
    for _, r in df.iterrows():
        nama = str(r.get(nama_col, "")).strip()
        if not nama or nama.lower() in ("nan", "none", "nama", "nama siswa", "nama peserta"):
            continue
        kelas = default_kelas
        if kelas_col is not None:
            kv = str(r.get(kelas_col, "")).strip()
            if kv and kv.lower() not in ("nan", "none"):
                kelas = kv
        items.append({"nama": nama, "kelas": kelas})
    return items


@app.route("/api/roster", methods=["GET", "POST", "DELETE"])
def api_roster():
    if request.method == "GET":
        roster = _load_roster()
        return jsonify({"ok": True, "roster": roster, "count": len(roster)})

    if request.method == "DELETE":
        if os.path.exists(ROSTER_FILE):
            os.remove(ROSTER_FILE)
        return jsonify({"ok": True, "roster": [], "count": 0})

    default_kelas = request.form.get("default_kelas", "").strip()
    items = []
    f = request.files.get("roster_file")
    if f and f.filename:
        try:
            items.extend(_parse_roster_file(f, default_kelas=default_kelas))
        except Exception as e:
            return jsonify({"ok": False, "error": f"Gagal membaca file absensi: {e}"}), 400
    raw_text = request.form.get("roster_text", "").strip()
    if raw_text:
        items.extend(_parse_roster_text(raw_text, default_kelas=default_kelas))

    # Deduplikasi sambil mempertahankan urutan absensi
    seen = set()
    clean_items = []
    for it in items:
        key = it["nama"].strip().lower()
        if key and key not in seen:
            seen.add(key)
            clean_items.append({"nama": it["nama"].strip(), "kelas": it.get("kelas", "").strip()})

    if not clean_items:
        return jsonify({"ok": False, "error": "Tidak ada nama siswa yang terbaca. Upload file Excel/CSV atau tempel daftar nama."}), 400

    with open(ROSTER_FILE, "w", encoding="utf-8") as rf:
        json.dump(clean_items, rf, indent=2, ensure_ascii=False)
    return jsonify({"ok": True, "roster": clean_items, "count": len(clean_items)})


@app.route("/api/item-analysis")
def api_item_analysis():
    if not os.path.exists(BATCH_STATE_FILE):
        return jsonify({"ok": False, "error": "Belum ada data koreksi terbaru."}), 404
    with open(BATCH_STATE_FILE, "r", encoding="utf-8") as sf:
        state = json.load(sf)
    students = state.get("students", [])
    if not students:
        return jsonify({"ok": False, "error": "Belum ada lembar siswa yang dikoreksi."}), 404
    items, summary = _compute_item_analysis(
        students,
        state.get("answer_key", {}),
        int(state.get("total_questions", 30))
    )
    return jsonify({"ok": True, "items": items, "summary": summary})


@app.route("/get-student-detail/<int:student_idx>")
def get_student_detail(student_idx):
    if not os.path.exists(BATCH_STATE_FILE):
        return jsonify({"error": "Belum ada data koreksi terbaru."}), 404
    with open(BATCH_STATE_FILE, "r", encoding="utf-8") as sf:
        state = json.load(sf)
    students = state.get("students", [])
    if student_idx < 0 or student_idx >= len(students):
        return jsonify({"error": "Indeks siswa tidak valid."}), 404
    st = students[student_idx]
    used_names = [s.get("Nama Siswa", "") for i, s in enumerate(students) if i != student_idx and s.get("Nama Siswa")]
    return jsonify({
        "filename": st.get("Nama File", ""),
        "nama_siswa": st.get("Nama Siswa", ""),
        "kelas": st.get("Kelas", ""),
        "score_pg": st.get("Nilai PG", st.get("Nilai Akhir", 0)),
        "score_essay": st.get("Nilai Essay", 0),
        "score": st.get("Nilai Akhir", 0),
        "scoring_mode": state.get("scoring_mode", "per_soal"),
        "points_val": state.get("points_val"),
        "total_questions": state.get("total_questions", 30),
        "total_students": len(students),
        "used_names": used_names,
        "answer_key": state.get("answer_key", {}),
        "answers": st.get("_raw_answers", {}),
        "id_crop_url": st.get("id_crop_url"),
        "essay_crop_url": st.get("essay_crop_url"),
        "annotated_url": st.get("annotated_url"),
        "table_crop_url": st.get("table_crop_url"),
        "notes": st.get("Catatan Cek", "")
    })


@app.route("/update-student-answers/<int:student_idx>", methods=["POST"])
def update_student_answers(student_idx):
    if not os.path.exists(BATCH_STATE_FILE):
        return jsonify({"error": "Belum ada data koreksi terbaru."}), 404
    with open(BATCH_STATE_FILE, "r", encoding="utf-8") as sf:
        state = json.load(sf)
    students = state.get("students", [])
    if student_idx < 0 or student_idx >= len(students):
        return jsonify({"error": "Indeks siswa tidak valid."}), 404

    payload = request.get_json(silent=True) or {}
    new_ans = payload.get("answers", {})
    total_q = int(state.get("total_questions", 30))
    answer_key = state.get("answer_key", {})
    scoring_mode = state.get("scoring_mode", "per_soal")
    points_val = state.get("points_val")

    st = students[student_idx]
    benar, salah, kosong, ganda = 0, 0, 0, 0
    ganda_nums, kosong_nums = [], []
    clean_answers = {}

    for q in range(1, total_q + 1):
        qs = str(q)
        ans = str(new_ans.get(qs, st.get("_raw_answers", {}).get(qs, "KOSONG"))).upper().strip()
        clean_answers[qs] = ans
        kunci = answer_key.get(qs)
        is_ok = False
        if ans == "KOSONG":
            kosong += 1
            kosong_nums.append(qs)
        elif ans == "DOUBLE":
            ganda += 1
            ganda_nums.append(qs)
        elif kunci and ans == kunci:
            benar += 1
            is_ok = True
        else:
            salah += 1
        st[f"No_{q:02d}"] = f"{ans} ({'V' if is_ok else 'X'})"

    if scoring_mode == "per_soal" and points_val:
        score_pg = round(benar * float(points_val), 2)
    else:
        score_pg = round((benar / float(total_q)) * 100.0, 2) if total_q > 0 else 0.0

    # Nama Siswa, Kelas, dan Nilai Essay + Nilai Akhir Gabungan
    if "nama_siswa" in payload:
        st["Nama Siswa"] = str(payload.get("nama_siswa") or "").strip()
    if "kelas" in payload:
        st["Kelas"] = str(payload.get("kelas") or "").strip()
    try:
        score_essay = round(float(payload.get("nilai_essay", st.get("Nilai Essay", 0.0)) or 0.0), 2)
    except (ValueError, TypeError):
        score_essay = 0.0
    score_akhir = round(score_pg + score_essay, 2)

    total_checked = benar + salah + kosong + ganda
    notes = ["Diverifikasi Manual"]
    if ganda_nums:
        notes.append("Ganda: No." + ",".join(ganda_nums))
    if kosong_nums:
        notes.append("Kosong: No." + ",".join(kosong_nums[:8]))
    notes_str = " | ".join(notes)

    st["Nilai PG"] = score_pg
    st["Nilai Essay"] = score_essay
    st["Nilai Akhir"] = score_akhir
    st["Benar"] = benar
    st["Salah"] = salah
    st["Kosong"] = kosong
    st["Ganda"] = ganda
    st["Total Soal"] = f"{total_checked}/{total_q}"
    st["Catatan Cek"] = notes_str
    st["_raw_answers"] = clean_answers

    extra_meta = {k: v for k, v in state.items() if k not in ("students", "answer_key", "total_questions", "scoring_mode", "points_val")}
    _save_batch_state_and_excel(students, {int(k): v for k, v in answer_key.items()}, total_q, scoring_mode, points_val, extra_meta=extra_meta)

    return jsonify({
        "filename": st.get("Nama File", ""),
        "nama_siswa": st.get("Nama Siswa", ""),
        "kelas": st.get("Kelas", ""),
        "score_pg": score_pg,
        "score_essay": score_essay,
        "score": score_akhir,
        "benar": benar,
        "salah": salah,
        "kosong": kosong,
        "ganda": ganda,
        "total_label": f"{total_checked}/{total_q}",
        "notes": notes_str
    })


@app.route("/download-excel")
def download_excel():
    excel_path = os.path.join(OUTPUT_FOLDER, "REKAP_NILAI_UJIAN.xlsx")
    if os.path.exists(excel_path):
        return send_file(excel_path, as_attachment=True, download_name="REKAP_NILAI_UJIAN_SMA_YKPP.xlsx")
    flash("File Excel rekap belum tersedia.", "warning")
    return redirect("/")


@app.route("/download-proofs-zip")
def download_proofs_zip():
    """Mengunduh seluruh bukti koreksi PG, foto essay, dan rekap Excel dalam 1 file ZIP (hemat RAM)."""
    if not os.path.exists(BATCH_STATE_FILE):
        flash("Belum ada hasil koreksi terbaru untuk diunduh.", "warning")
        return redirect("/")
    with open(BATCH_STATE_FILE, "r", encoding="utf-8") as sf:
        state = json.load(sf)
    students = state.get("students", [])
    if not students:
        flash("Belum ada lembar siswa yang dikoreksi.", "warning")
        return redirect("/")

    zip_path = os.path.join(OUTPUT_FOLDER, "BUKTI_KOREKSI_LJK_LENGKAP.zip")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        excel_path = os.path.join(OUTPUT_FOLDER, "REKAP_NILAI_UJIAN.xlsx")
        if os.path.exists(excel_path):
            zf.write(excel_path, arcname="00_REKAP_NILAI_DAN_ANALISIS.xlsx")

        for idx, st in enumerate(students, 1):
            label_raw = st.get("Nama Siswa") or os.path.splitext(st.get("Nama File", f"siswa_{idx}"))[0]
            label_safe = re.sub(r"[^a-zA-Z0-9_\- ]", "_", str(label_raw)).strip().replace(" ", "_")[:45] or f"siswa_{idx}"
            pg_val = st.get("Nilai PG", st.get("Nilai Akhir", 0))
            akhir_val = st.get("Nilai Akhir", 0)

            ann_url = st.get("annotated_url") or ""
            if ann_url.startswith("/annotated-img/"):
                ann_file = os.path.join(OUTPUT_FOLDER, ann_url.split("/annotated-img/", 1)[1])
                if os.path.exists(ann_file):
                    zf.write(ann_file, arcname=f"01_Bukti_Koreksi_PG/{idx:02d}_{label_safe}_PG{pg_val}_Akhir{akhir_val}.jpg")

            essay_url = st.get("essay_crop_url") or ""
            if essay_url.startswith("/essay-crop/"):
                essay_file = os.path.join(OUTPUT_FOLDER, "uraian_essay", essay_url.split("/essay-crop/", 1)[1])
                if os.path.exists(essay_file):
                    zf.write(essay_file, arcname=f"02_Foto_Uraian_Essay/{idx:02d}_{label_safe}_Essay.jpg")

    return send_file(zip_path, as_attachment=True, download_name="BUKTI_KOREKSI_LJK_LENGKAP.zip")

if __name__ == "__main__":
    import time
    import threading
    import webbrowser

    port_main = int(os.environ.get("PORT", 5000))

    def run_port_5050():
        try:
            app.run(host="0.0.0.0", port=5050, debug=False, use_reloader=False)
        except Exception:
            pass

    def open_browser():
        time.sleep(1.2)
        webbrowser.open(f"http://127.0.0.1:{port_main}")

    local_ip = get_local_ip()
    if "PORT" not in os.environ:
        threading.Thread(target=run_port_5050, daemon=True).start()
        threading.Thread(target=open_browser, daemon=True).start()

    print("=" * 65)
    print("  SISTEM OMR DAN LJK DIGITAL - SMA YKPP PENDOPO BERJALAN")
    print(f"  - Akses di Laptop Ini       : http://127.0.0.1:{port_main}")
    print(f"  - Akses Rekan Satu Wi-Fi/LAN: http://{local_ip}:{port_main}")
    print("=" * 65)
    app.run(host="0.0.0.0", port=port_main, debug=False, use_reloader=False)
