## 4.x.6 So sánh lại hai mô hình embedding trên tập khó dựng từ đồ án thật

> **Mã PI:** 3.4 — **Yêu cầu:** AISV-03, AISV-04 — bổ sung cho [mục 4.x.2](02-so-sanh-mo-hinh-embedding.md)

### Lý do

Phản biện của bake-off ở mục 4.x.2 có hai điểm. (1) Trên tập `CAU`, cả hai mô hình đều đạt AUC 1,0000, nên quy tắc "e5 phải hơn bkai ≥ 0,05 trên CẢ `CAU` và `DOAN`" không bao giờ chọn được e5. (2) Cách gán nhãn và chọn 80 cặp tự soạn chưa được mô tả. Mục này dựng một tập khó hơn từ văn bản đồ án thật, rồi chấm lại cả hai mô hình bằng đúng tiền xử lý của harness cũ: bkai dùng NFC rồi tách từ `underthesea.word_tokenize`, không tiền tố; e5 dùng NFC và thêm `"query: "` ở cả hai phía. Cả hai dùng `normalize_embeddings=True`, CPU, 4 luồng, batch 32, và mỗi tiến trình chỉ nạp một mô hình.

### Dữ liệu và cách gán nhãn

Nguồn là kho nguồn của hai bộ đánh giá kiểu PAN ở [mục 4.x.5](05-danh-gia-kieu-pan.md), gồm 91 đồ án thật khác nhau (hợp của bộ v1 và v2). Mọi văn bản được trích lại từ PDF bằng hàm trích xuất production hiện tại. Bản trích của bộ v1 còn lỗi dính chữ, nên đoạn gốc được lấy lại từ bản trích mới. Cả 40/40 đoạn gốc khớp được khi bỏ khoảng trắng. Dữ liệu và kết quả nằm ngoài kho git (`du-lieu-bao-cao/bakeoff-kho/`), và trang này chỉ ghi số tổng hợp.

**Nhãn có được từ cách dựng tập, không có bước gán nhãn bằng tay:**

| Nhóm | Nhãn | Cách dựng |
|---|---:|---|
| Diễn đạt lại (`DIEN_DAT_LAI`) | 1 | Cặp (đoạn gốc, bản diễn đạt lại) của 40 ca `llm` trong bộ PAN v1 và v2. Đoạn gốc gồm 3–8 câu thân bài liền nhau, 60–250 âm tiết, của một đồ án thật. Bản diễn đạt lại do mô hình ngôn ngữ lớn viết theo chỉ dẫn tránh chép nguyên văn các đoạn dài. |
| Cùng lĩnh vực (`CUNG_LINH_VUC`) | 0 | Với mỗi đoạn hoặc câu gốc, lấy 2 đoạn hoặc câu của **2 đồ án khác** trong kho nguồn. Đây là hai ứng viên xếp hạng cao nhất theo TF-IDF trên âm tiết (phương pháp từ vựng, không dùng mô hình nào trong hai mô hình được so sánh), với độ dài lệch không quá ±25 % (đoạn) hoặc ±50 % (câu). Ứng viên có chung một 8-gram âm tiết với đoạn gốc bị loại vì nghi là chép nguyên văn giữa các đồ án: 15 đoạn và 5 câu bị loại theo luật này. Ứng viên lấy theo đúng bộ lọc thân bài dùng để chọn đoạn gốc, tổng cộng 38 204 đoạn và 19 414 câu. |
| Không liên quan (`KHONG_LIEN_QUAN`) | 0 | Một đoạn hoặc câu ngẫu nhiên của một đồ án khác, cứ hai mẫu gốc lấy một, seed 20261206. |

**Mức câu** chỉ dùng các ca có căn chỉnh không mơ hồ. Điều kiện là đoạn gốc và bản diễn đạt lại có cùng số câu (≥ 2, tách bằng hàm tách câu production), và với mọi i, câu i của hai bên là cặp khớp tốt nhất **lẫn nhau** theo TF-IDF. 29 trong 40 ca đạt điều kiện này và cho 113 cặp câu dương. 11 ca còn lại bị bỏ ở mức câu vì LLM đã gộp hoặc tách câu.

| Loại | Diễn đạt lại | Cùng lĩnh vực | Không liên quan | Tổng |
|---|---:|---:|---:|---:|
| Đoạn (`DOAN`) | 40 | 80 | 20 | 140 |
| Câu (`CAU`) | 113 | 226 | 57 | 396 |

### Kết quả

Các chỉ số được định nghĩa như ở mục 4.x.2. *AUC khó* chỉ xét cặp diễn đạt lại so với cặp cùng lĩnh vực. Khoảng tin cậy 95 % của chênh lệch AUC (e5 − bkai) lấy theo bootstrap ghép cặp: 2000 lần lấy mẫu lại, phân tầng theo nhãn, dùng cùng chỉ số mẫu cho hai mô hình.

| Loại | Chỉ số | bkai | e5 |
|---|---|---:|---:|
| Đoạn | AUC | 0.9998 | 1.0000 |
| Đoạn | AUC khó | 0.9997 | 1.0000 |
| Đoạn | TB cosine dương / âm | 0.8785 / 0.3063 | 0.9807 / 0.8800 |
| Đoạn | TB cosine cùng lĩnh vực / không liên quan | 0.3444 / 0.1539 | 0.8904 / 0.8380 |
| Đoạn | Gap | 0.5722 | 0.1007 |
| Đoạn | Margin | −0.0290 | 0.0122 |
| Đoạn | Độ chính xác tốt nhất (ngưỡng) | 0.9929 (0.689) | 1.0000 (0.964) |
| Câu | AUC | 0.9836 | 0.9978 |
| Câu | AUC khó | 0.9794 | 0.9972 |
| Câu | TB cosine dương / âm | 0.8095 / 0.3005 | 0.9728 / 0.8738 |
| Câu | TB cosine cùng lĩnh vực / không liên quan | 0.3576 / 0.0743 | 0.8874 / 0.8201 |
| Câu | Gap | 0.5090 | 0.0990 |
| Câu | Margin | −0.4522 | −0.0334 |
| Câu | Độ chính xác tốt nhất (ngưỡng) | 0.9419 (0.612) | 0.9823 (0.942) |

| Chênh AUC e5 − bkai | Giá trị | CI 95 % (bootstrap) | Tỷ lệ mẫu bootstrap có chênh ≥ 0,05 |
|---|---:|---|---:|
| Đoạn, AUC | +0.0002 | [0.0000; 0.0015] | 0 % |
| Đoạn, AUC khó | +0.0003 | [0.0000; 0.0019] | 0 % |
| Câu, AUC | +0.0142 | [0.0063; 0.0239] | 0 % |
| Câu, AUC khó | +0.0178 | [0.0080; 0.0297] | 0 % |

**Áp quy tắc đăng ký trước:** chênh AUC là +0,0002 trên `DOAN` và +0,0142 trên `CAU`, cả hai đều < 0,05, nên kết quả là `MAC_DINH_BKAI` và **vẫn chọn bkai**. Ở tập này, quy tắc có thể chọn e5 trên cả hai mức, vì trần AUC của bkai còn chỗ cho e5 vượt ≥ 0,05 (0,9836 ở mức câu). Dù vậy, cận trên CI 95 % của chênh lệch là 0,024 ở mức câu và 0,0015 ở mức đoạn, đều dưới 0,05, nên kết luận giữ bkai không phụ thuộc vào việc tập hiện tại bão hòa. Cổng độ trễ và bộ nhớ không đo lại; ở lần đo ngày 2026-09-28 cả hai mô hình đều qua.

Nhận xét:

- e5 tách tốt hơn bkai ở mức câu, có ý nghĩa thống kê (CI không chứa 0) nhưng mức chênh nhỏ. Ở mức đoạn, hai mô hình ngang nhau.
- e5 dồn mọi cosine vào khoảng hẹp 0,82–0,98: gap chỉ khoảng 0,10, so với khoảng 0,51–0,57 của bkai. Ngưỡng của e5 vì vậy nằm ở khoảng 0,94–0,96 và rất nhạy với sai số. Ngưỡng `nguong_doan` = 67,7 % hiệu chỉnh cho bkai không dùng được cho e5.
- **Tập này vẫn dễ ở mức đoạn.** Ngay cả điểm TF-IDF âm tiết dùng để chọn âm cũng đạt AUC 0,9998 ở mức đoạn và 0,9610 ở mức câu. Bản diễn đạt lại của LLM giữ lại nhiều từ vựng của đoạn gốc (TF-IDF trung bình 0,72 với cặp dương, so với 0,33 với cặp cùng lĩnh vực). Mức câu là nơi duy nhất trong tập này phân biệt được hai mô hình.

### Vì sao bake-off mức câu đạt 1,0 mà tín hiệu ngữ nghĩa câu khi hiệu chỉnh chỉ đạt 0,7983

Hai con số đo hai đại lượng khác nhau. Bake-off tính cosine của **một cặp cô lập**. Hiệu chỉnh (`calibrate.py tune` → `pipeline.score_document`) cho mỗi câu của tài liệu B điểm `sem_score`, là cosine **lớn nhất với mọi câu tài liệu trong kho** (tìm FAISS top-k, bỏ nguồn bị loại trừ). Kho ở đây là 2 208 câu của 25 tài liệu A trong bộ dữ liệu tổng hợp. Cặp dương là câu B thuộc đoạn diễn đạt lại (222 câu); cặp âm là câu B tự viết (1 064 câu). Phân tích lại bằng đúng mô hình bkai, đúng hàm tách câu và đúng hàm gán nhãn của `calibrate.py` (script phân tích tạm, không đưa vào repo):

| Cách chấm câu | TB dương | TB âm | AUC |
|---|---:|---:|---:|
| Max trên toàn kho 2 208 câu (đúng hiệu chỉnh, tái hiện được) | 0.7676 | 0.6340 | **0.7983** |
| Cặp cô lập kiểu bake-off: dương = max trong đoạn nguồn; âm = 1 câu ngẫu nhiên của một tài liệu A khác | 0.7074 | 0.1064 | **0.9996** |
| Như trên, âm = 1 câu ngẫu nhiên của chính tài liệu A trong cặp | 0.7074 | 0.1290 | 0.9979 |
| Max chỉ trong tài liệu A của cặp (cả dương và âm) | — | — | 0.9138 |

Khi giữ điểm dương như hiệu chỉnh và chỉ cho câu âm lấy max trên m tài liệu A ngẫu nhiên, AUC giảm đều theo kích thước kho:

| m tài liệu trong kho | 1 | 2 | 5 | 10 | 25 |
|---|---:|---:|---:|---:|---:|
| TB max của câu âm | 0.4046 | 0.4683 | 0.5388 | 0.5851 | 0.6340 |
| AUC | 0.9673 | 0.9482 | 0.9120 | 0.8636 | 0.7983 |

Giả thuyết "khác biệt nằm ở max trên cả kho so với cặp cô lập" **đúng**, với một điều chỉnh: kho hiệu chỉnh có 2 208 câu của 25 tài liệu thuộc 8 cụm lĩnh vực, không phải "hàng nghìn câu cùng lĩnh vực". Câu tự viết có TB max gần như nhau dù nằm trong cặp nào: 0,627 (cặp chép nguyên văn), 0,630 (cùng lĩnh vực), 0,639 (diễn đạt lại), 0,640 (không liên quan). Như vậy cái kéo AUC xuống là phép lấy max trên rất nhiều câu viết theo khuôn chung của đồ án, không phải sự gần gũi về chủ đề với tài liệu A của cặp. Bộ dữ liệu tổng hợp sinh câu từ các khuôn mẫu chung, điều này có lẽ làm hiệu ứng mạnh hơn so với đồ án thật. Phía dương cũng yếu hơn bake-off: 22,5 % câu diễn đạt lại có câu gần nhất không thuộc đúng tài liệu nguồn. Để so sánh: ở bake-off, TB cosine của câu âm cùng lĩnh vực là 0,2246, còn câu âm khi hiệu chỉnh có TB max 0,634, cao hơn cả TB cặp dương của bake-off (0,6298). Đây cũng là lý do triển khai thêm luật đoạn (cờ ngữ nghĩa chỉ được giữ khi có ≥ 2 câu liên tiếp cùng nguồn) và vì sao các ngưỡng phải hiệu chỉnh trên kho thay vì lấy từ bake-off.

### Hạn chế

- Cặp dương do LLM diễn đạt lại, không phải sinh viên. Cặp dương là (văn bản người viết, văn bản LLM), còn cặp âm là (văn bản người viết, văn bản người viết), nên phong cách LLM có thể là một yếu tố gây nhiễu.
- 40 đoạn gốc lấy từ 31 đồ án; 113 cặp câu dương thuộc 29 ca nên không độc lập hoàn toàn, và CI bootstrap theo cặp có thể hơi hẹp.
- Âm "cùng lĩnh vực" được xếp hạng bằng phương pháp từ vựng. Âm khó hơn, chẳng hạn đoạn khác của **cùng** đồ án hoặc âm chọn theo ngữ nghĩa, chưa được thử.
- Không cặp đoạn nào vượt độ dài tối đa của mô hình (bkai 256, e5 512 token), nên không có văn bản nào bị cắt.

### Chạy lại

```bash
PY=ai-service/.venv/bin/python   # cùng phiên bản gói với tools/bakeoff/uv.lock
$PY tools/bakeoff/tao_cap_kho.py tao                  # dựng tập (không nạp mô hình)
$PY tools/bakeoff/tao_cap_kho.py cham --profile bkai  # mỗi mô hình một tiến trình
$PY tools/bakeoff/tao_cap_kho.py cham --profile e5
$PY tools/bakeoff/tao_cap_kho.py tong-hop             # chỉ số, bootstrap, quy tắc
```

Thời gian trên máy phát triển: dựng tập khoảng 1 phút (trích lại 91 PDF). Mỗi mô hình mất khoảng 1,5–2 phút để encode 1 072 văn bản: bkai 81,7 s, RSS đỉnh 1 258 MB; e5 83,1 s, RSS đỉnh 1 917 MB. Bước tổng hợp mất khoảng 20 s.
