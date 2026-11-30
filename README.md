# Bot tải Facebook Reel (không AI)
1. Telegram: mở @BotFather, /newbot, đặt tên và username kết thúc bằng bot. Lưu token bí mật.
2. Lấy ID số Telegram của bạn (ví dụ @userinfobot, dịch vụ bên thứ ba; không gửi token cho dịch vụ này).
3. Tạo repo Private trên https://github.com/new, upload các file đã giải nén vào thư mục gốc.
4. Vào https://dashboard.render.com, New > Blueprint, chọn repo, điền TELEGRAM_BOT_TOKEN và TELEGRAM_OWNER_ID. WEBHOOK_SECRET tự sinh. Chọn Apply/Deploy.
5. Nếu tạo Web Service thủ công, chọn Docker, Free, health check / và tự tạo WEBHOOK_SECRET ngẫu nhiên chỉ gồm chữ, số, dấu gạch ngang hoặc gạch dưới. Render tự cung cấp RENDER_EXTERNAL_URL.
6. Logs có Webhook registered, URL web trả OK. Gửi link Reel công khai qua chat riêng với bot. Nếu dùng cùng token với bot cũ, webhook mới thay thế webhook cũ.
7. Bot gửi 3 file: MP4, PNG frame đầu, TXT caption. Nếu caption không có trong metadata, TXT sẽ ghi rõ không lấy được; không dùng title thay caption. Dùng file document để giữ chất lượng ảnh.

Giới hạn: tối đa 10 link/tin, 40 link chờ, một tác vụ mỗi lần, video tối đa 5 phút và 49 MB. Không có OpenAI API. Render Free ngủ sau 15 phút không nhận truy cập; webhook có thể đánh thức server nhưng hàng đợi RAM có thể mất khi restart hoặc ngủ. Facebook có thể chặn IP cloud hoặc không trả caption đầy đủ. Chỉ dùng nội dung được phép tải và tái sử dụng. Không công khai token. Khi yt-dlp lỗi do Facebook thay đổi, thử redeploy với Clear build cache để cập nhật thư viện. Không bảo đảm mọi Reel tải được. Chưa kiểm thử trực tiếp với token hoặc Facebook thật.
