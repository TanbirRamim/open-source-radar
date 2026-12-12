# 10. Đọc hiểu codebase

Một rào cản đầu tiên thường gặp là mở một dự án với hàng nghìn tệp và không biết bắt đầu từ đâu. Bạn không cần hiểu toàn bộ, chỉ cần con đường từ issue đến đoạn code bạn sẽ thay đổi.

## Bắt đầu tìm ở đâu

Khi tải một repository mới về, đừng cố đọc từng tệp. Hãy dùng những điểm khởi đầu sau:

- **Đọc tài liệu nền tảng:**
  - **`README.md`:** Giải thích dự án thực sự làm gì, được tổ chức ra sao, và cách thiết lập cũng như chạy ứng dụng trên máy của bạn.
  - **`CONTRIBUTING.md`:** Giải thích quy định của dự án dành cho người đóng góp, gồm hướng dẫn phong cách code, cách mở pull request, và cách maintainer mong bạn gửi thay đổi.
- **Tìm và chạy test:**
  - **Test là gì?** Test là các tệp code riêng được viết để tự động kiểm tra xem ứng dụng có hoạt động đúng không, mà không cần bấm thử thủ công từng tính năng.
  - **Chúng nằm ở đâu?** Hãy tìm thư mục chuyên dụng `tests/` hoặc `test/` ở thư mục gốc, hoặc xem cạnh các tệp mã nguồn để tìm tên tệp như `auth.test.js` hay `auth_spec.rb`.
  - **Chạy chúng thế nào:** Xem `README.md` hoặc `CONTRIBUTING.md` để biết lệnh chính xác (chẳng hạn `npm test`, `pytest` hoặc `cargo test`). Chạy test giúp xác nhận thiết lập của bạn hoạt động.
- **Tìm nội dung lỗi hoặc chuỗi giao diện từ issue:** Nếu issue của bạn nhắc đến một thông báo lỗi hoặc nhãn nút cụ thể, hãy dùng tìm kiếm toàn cục của trình soạn thảo (`Ctrl+Shift+F` hoặc `Cmd+Shift+F`) để tìm chính xác nơi đoạn văn bản đó được định nghĩa trong code.

## Khảo cổ học với Git

Khi tìm ra tệp bạn cần sửa, Git có thể cho bạn biết lịch sử của nó:

| Lệnh | Tác dụng |
| --- | --- |
| `git log -p path/to/file` | Xem mọi thay đổi từng được thực hiện với một tệp và lý do |
| `git blame path/to/file` | Xem ai viết từng dòng và trong commit nào |

## Lần theo luồng thực thi và lịch sử

- **Lần theo từ điểm khởi đầu:** Tìm nơi quá trình thực thi bắt đầu (chẳng hạn `main()`, một trình xử lý tuyến API, hoặc component giao diện chính) rồi lần theo các lời gọi hàm đi xuống phần logic.
- **Xem các pull request đã merge gần đây:** Tìm trong các PR đã đóng của repository những PR có động đến cùng khu vực đó. Chúng là bản mẫu cho cách maintainer mong muốn thay đổi được định dạng và kiểm thử.

## Danh sách kiểm tra

- [ ] Tôi đã đọc `README.md` để hiểu dự án làm gì và cách chạy nó.
- [ ] Tôi đã đọc `CONTRIBUTING.md` để biết quy định và hướng dẫn phong cách của dự án.
- [ ] Tôi đã tìm thấy bộ test, chạy nó và đảm bảo mọi test đều qua trên máy.
- [ ] Tôi đã tìm nội dung lỗi hoặc chuỗi giao diện từ issue để xác định các tệp liên quan.
- [ ] Tôi đã xem các PR đã merge gần đây hoặc lịch sử Git để có bối cảnh về quy ước.

Quay lại [mục lục hướng dẫn](README.md) · Tìm issue tiếp theo trong [mục lục issue](../../issues/README.md).
