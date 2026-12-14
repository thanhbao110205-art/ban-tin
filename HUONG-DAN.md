# Bản tin mỗi ngày: đưa lên thành trang web thật

Thư mục này là bản trang web chạy độc lập, không cần Claude. Khi đưa lên mạng, trang sẽ:
- tự lấy tin mới 3 lần mỗi ngày: 5 giờ sáng, 10 giờ sáng và 7 giờ tối (GitHub có thể chạy trễ vài phút),
- hiện ảnh thật của bài báo (trong Claude ảnh bị chặn nên chỉ có hình minh họa),
- cài được lên màn hình điện thoại như một ứng dụng, mở được cả khi mất mạng.

Phần AI chạy ngay trên GitHub khi lấy tin: script `ai_enrich.py` nhờ AI của Google (Gemini API) viết tóm tắt 2 câu cho từng tin, dịch tiêu đề và đoạn mở đầu tin tiếng Anh, chọn 3 từ vựng đáng học, và viết "5 ý chính hôm nay". Gói miễn phí giới hạn số lần gọi mỗi ngày cho từng mẫu AI, nên script dùng mẫu Gemini Flash-Lite trước và tự chuyển sang mẫu khác khi hết lượt; tin chưa kịp tóm tắt sẽ được làm ở lần chạy sau. Phần này cần một khóa Gemini API:

1. Vào Google AI Studio, đăng nhập Google, tạo API key.
2. Vào kho trên GitHub: **Settings → Secrets and variables → Actions → New repository secret**, tên `GEMINI_API_KEY`, dán khóa vào, bấm Add secret.
3. Vào tab **Actions**, chạy tay "Cập nhật tin 3 lần mỗi ngày" để thử.

Chưa có khóa thì trang vẫn chạy bình thường, chỉ thiếu phần tóm tắt. Kết quả AI lưu trong `ai_cache.json` nên mỗi lần chỉ hỏi về tin mới. (GitHub Models từng miễn phí nhưng GitHub đã ngừng hẳn từ 30/7/2026.)

## Các tệp trong thư mục

| Tệp | Dùng để |
|---|---|
| `index.html` | Trang chính: giao diện, lọc, lướt tin |
| `news.json` | Danh sách tin. Script tự ghi lại tệp này |
| `scripts/fetch_news.py` | Script Python đọc RSS các báo, gộp tin trùng, ghi ra `news.json`. Sửa danh sách báo ở đầu tệp (`FEEDS`) |
| `scripts/ai_enrich.py` | Thêm tóm tắt, bản dịch, từ vựng và 5 ý chính bằng Gemini API (cần khóa) |
| `ai_cache.json` | Phần AI đã làm, để lần sau không làm lại |
| `.github/workflows/update-news.yml` | Lịch cho GitHub tự chạy script mỗi sáng |
| `manifest.webmanifest`, `sw.js`, `icon*.png`, `icon.svg` | Để cài lên màn hình điện thoại (PWA) |

## Bước 1. Thử trên máy tính (10 phút)

1. Mở cửa sổ lệnh (Terminal hoặc PowerShell) tại thư mục này.
2. Lấy tin thật: `python scripts/fetch_news.py` (thấy dòng "Đã ghi ... tin" là được).
3. Mở trang: `python -m http.server 8000`, rồi vào trình duyệt gõ `http://localhost:8000`.
   Không mở thẳng tệp `index.html` bằng cách bấm đúp, vì trình duyệt sẽ chặn việc đọc `news.json`.

## Bước 2. Đưa lên GitHub Pages (miễn phí)

1. Tạo kho mới trên GitHub, ví dụ `ban-tin`.
   - Kho công khai: bật Pages được ngay, nhưng ai cũng xem được mã.
   - Kho riêng tư: cần GitHub Pro. Sinh viên xin miễn phí qua GitHub Student Developer Pack (dùng email trường).
   - Dù kho nào, trang web đăng lên thì ai có đường link cũng mở được.
2. Tải toàn bộ thư mục này lên kho (nhớ cả thư mục ẩn `.github`).
3. Vào **Settings → Pages**, phần Source chọn `Deploy from a branch`, nhánh `main`, thư mục `/ (root)`, bấm Save.
4. Vào **Settings → Actions → General**, mục Workflow permissions chọn `Read and write permissions`.
5. Vào tab **Actions**, chọn "Cập nhật tin mỗi sáng", bấm **Run workflow** để chạy thử lần đầu.
6. Sau 1–2 phút, trang có ở địa chỉ `https://<tên-github>.github.io/ban-tin/`.

## Bước 3. Cài lên điện thoại

- **Android (Chrome):** mở trang, bấm menu ⋮ → "Thêm vào màn hình chính" hoặc "Cài đặt ứng dụng".
- **iPhone (Safari):** mở trang, bấm nút Chia sẻ → "Thêm vào MH chính".

## Khi có lỗi

- Tab Actions báo đỏ: bấm vào lần chạy đó để xem dòng `LỖI ...`. Thường là một báo đổi đường RSS hoặc chặn máy GitHub; script vẫn ghi tin của các báo còn lại.
- Trang không hiện tin mới: điện thoại còn giữ bản cũ, kéo xuống để tải lại hoặc mở lại ứng dụng.
- Một số báo Việt có thể chặn máy chủ GitHub ở nước ngoài. Nếu vậy cần cách khác (để sau).

## Ý tưởng nâng cấp sau

1. Thông báo lên điện thoại khi có tin nóng hoặc khi tới giờ ôn thẻ.
2. Trang "Tuần này": gom tin nổi bật 7 ngày, kèm từ vựng của tuần.
3. Bài đọc dài cuối tuần: chọn 1 bài Aeon hoặc Quanta, chia đoạn, dịch song song.
