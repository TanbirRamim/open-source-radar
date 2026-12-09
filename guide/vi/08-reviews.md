# 8. Review, phản hồi và khi PR bị từ chối

Mở pull request là chặng giữa của quá trình, không phải điểm kết thúc. Cách bạn xử lý review sẽ quyết định PR có được merge hay không.

## Khi CI thất bại

1. Mở check đang thất bại và đọc log từ lỗi đầu tiên, không phải dòng cuối cùng.
2. Xác định liệu lỗi có do thay đổi của bạn không:
   - **Lỗi định dạng hoặc lint:** chạy formatter hoặc linter trên máy, rồi commit kết quả.
   - **Test thuộc phần bạn đã sửa bị lỗi:** sửa trên máy rồi push lại.
   - **Test không liên quan cũng thất bại trên branch mặc định, hoặc job có vẻ không ổn định (flaky; timeout, lỗi mạng):** nói rõ trong một bình luận, kèm link đến cùng lỗi ở nơi khác. Đừng cố sửa lỗi không liên quan trong PR của bạn trừ khi được yêu cầu.
3. Push các bản sửa thành commit mới, trừ khi dự án yêu cầu squash.

Nhiều dự án yêu cầu maintainer phê duyệt lần chạy CI của contributor lần đầu. Nếu check hiển thị “awaiting approval”, đó là chuyện bình thường: hãy chờ.

## Khi nhận được yêu cầu thay đổi

- **Đọc hết mọi bình luận trước khi trả lời.** Một số bình luận liên quan đến nhau.
- **Thực hiện thay đổi được yêu cầu hoặc giải thích vì sao không.** Không đồng ý cũng được, miễn là bạn nêu lý do; đừng lờ bình luận.
- **Trả lời từng bình luận** bằng nội dung bạn đã làm (ví dụ "Done in abc123", nghĩa là "Đã sửa trong commit abc123", hoặc "Changed to use the existing helper", nghĩa là "Đã chuyển sang dùng helper có sẵn"). Hãy để reviewer tự giải quyết các cuộc trao đổi, trừ khi dự án yêu cầu bạn làm việc đó.
- **Push thay đổi rồi yêu cầu review lại** bằng nút trên pull request, hoặc để lại một bình luận ngắn nói rằng PR đã sẵn sàng để review lại.
- **Giữ đúng phạm vi.** Nếu reviewer yêu cầu thêm một phần việc lớn hơn nhiều, hãy đề xuất tạo issue riêng để làm tiếp thay vì mở rộng PR.

Bình luận review nói về code, không phải con người bạn. Kể cả contributor nhiều kinh nghiệm cũng thường phải trải qua vài vòng review khi tham gia một dự án mới.

## Reviewer tự động

Một số dự án dùng bot để review tự động. Hãy xem nhận xét của bot là gợi ý: sửa những vấn đề có thật mà bot tìm ra, và lịch sự nói rõ nếu một đề xuất không phù hợp. Maintainer mới là người đưa ra quyết định cuối cùng.

## Khi chưa có phản hồi

Im lặng là chuyện thường gặp; thường mọi người chỉ đang bận, chứ không phải họ từ chối.

- Sau một hoặc hai tuần, bạn có thể hỏi thăm nhẹ nhàng một lần ([chương 7](07-communication.md)).
- Kiểm tra xem dự án có hàng đợi review hoặc nhãn như `waiting-on-review` không.
- Giữ branch ở trạng thái có thể merge: xử lý xung đột khi chúng xuất hiện.
- Sau một tháng trở lên, bạn có thể hỏi xem thay đổi đó còn cần thiết không. Nếu không, tự đóng PR cũng không sao và maintainer sẽ trân trọng điều đó.

## Khi pull request bị đóng

Điều này xảy ra với tất cả mọi người. Một số lý do thường gặp:

| Lý do | Nên làm gì |
| --- | --- |
| Người khác đã sửa trước | Đóng PR của bạn, cảm ơn họ, rồi lần sau hãy chọn issue khác sớm hơn ngay sau khi issue được đăng. |
| Maintainer muốn một cách tiếp cận khác | Hỏi xem họ có chấp nhận bản sửa theo hướng mới không, hoặc để họ tự làm theo cách của mình. |
| Thay đổi nằm ngoài phạm vi dự án | Chấp nhận điều đó; hỏi xem plugin hoặc package riêng có phù hợp hơn không. |
| Chất lượng thấp hoặc chưa rõ ràng | Đọc kỹ feedback; pull request tiếp theo của bạn ở dự án đó cần tốt hơn rõ rệt. |
| Bot tự động đóng | Đọc bình luận của bot và tệp workflow; sửa theo yêu cầu hoặc liên hệ maintainer. |
| Không có phản hồi, bị đóng vì quá lâu không hoạt động | Lịch sự hỏi xem họ có muốn mở lại PR không; nếu không, hãy chuyển sang việc khác. |

Một pull request đã đóng nhưng có câu trả lời lịch sự, mang tính xây dựng vẫn để lại ấn tượng tốt.

## Sau khi merge

- Xóa branch của bạn (GitHub có nút để làm việc này).
- Cập nhật branch mặc định trên fork của bạn (xem cách thêm remote `upstream` ở [chương 5](05-first-pull-request.md)): `git fetch upstream && git switch main && git rebase upstream/main && git push`.
- Ghi lại điều bạn học được về quy trình của dự án. Pull request thứ hai của bạn ở đó sẽ nhanh hơn nhiều.

## Danh sách kiểm tra

- [ ] Tôi đã đọc log CI từ lỗi đầu tiên và phân biệt lỗi do thay đổi của mình với lỗi đã có từ trước.
- [ ] Tôi đã trả lời mọi bình luận review và yêu cầu review lại.
- [ ] Tôi giữ phạm vi pull request nhỏ.
- [ ] Tôi hỏi thăm lịch sự, tối đa một lần mỗi tuần.

Tiếp theo: [Tiếp tục đóng góp](../09-keep-going.md) (English)
