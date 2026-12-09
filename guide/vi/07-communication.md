# 7. Trao đổi với maintainer

Maintainer thường là tình nguyện viên hoặc kỹ sư vốn đã bận rộn với công việc của mình nhưng vẫn dành thời gian xem xét đóng góp. Cách trao đổi rõ ràng, ngắn gọn và cụ thể giúp bạn nhận được phản hồi nhanh chóng, thân thiện hơn.

## Nhận phụ trách issue

Một số dự án muốn bạn bình luận trước khi bắt đầu; nơi khác chỉ nói “cứ mở PR”. Hãy đọc hướng dẫn đóng góp. Nếu bình luận, hãy viết sao cho hữu ích:

> Tôi đã tái hiện lỗi này trên phiên bản 4.2.1: `tool --flag ""` chạy lặp vô hạn thay vì hiển thị lỗi. Phần kiểm tra trong `src/prompt.ts` từ chối đầu vào trống nhưng không nêu lý do. Tôi định in thông báo validation rồi hỏi lại, kèm một test trong `prompt.test.ts`. Tôi bắt đầu theo hướng đó được chứ?

Cách này tốt hơn câu “Tôi làm issue này được không?” vì nó cho thấy bạn đã hiểu vấn đề, đồng thời giúp maintainer chỉnh hướng tiếp cận trước khi bạn mất thời gian.

Đừng nhận phụ trách nhiều issue cùng lúc, và đừng nhận issue nào nếu bạn không định bắt đầu trong tuần này.

## Xin trợ giúp

Khi bị mắc ở đâu đó, hãy hỏi ngay trên issue (hoặc trong kênh chat của dự án, nếu có) và nêu rõ:

- bạn đang cố làm gì
- bạn đã thử những gì
- chuyện gì xảy ra, kèm thông báo lỗi hoặc đầu ra chính xác
- môi trường của bạn nếu có liên quan (hệ điều hành, phiên bản ngôn ngữ, phiên bản dự án)

Hãy liên kết đến dòng code bạn đang hỏi. Trong lúc chờ, tiếp tục tìm hiểu; nếu tự tìm ra câu trả lời, hãy đăng câu trả lời lên issue.

## Viết mô tả pull request

Reviewer phải đọc nhiều pull request. Hãy viết sao cho họ hiểu được PR của bạn trong 30 giây.

**Tốt:**

> Fixes #1234.
>
> `login` cứ yêu cầu nhập lại tên người dùng khi tên này để trống, vì vòng lặp prompt bỏ qua lỗi mà `validateUsername` trả về. Giờ vòng lặp hiển thị thông báo validation trước khi hỏi lại.
>
> Đã thêm test trong `prompt.test.ts` và test này thất bại nếu chưa áp dụng bản sửa. `npm test` và `npm run lint` đều chạy qua trên máy.

**Vì sao cách này hiệu quả:** mô tả liên kết đến issue, giải thích điều gì sai và vì sao sai, cho biết bạn đã sửa gì và cách kiểm tra.

Tránh:

- Bản tóm tắt dài dòng được tạo tự động, liệt kê mọi tệp đã đổi hoặc thêm tiêu đề cho một thay đổi chỉ có mười dòng.
- Ngôn ngữ quảng bá (“PR này cải thiện đáng kể...”).
- Khẳng định những điều bạn chưa kiểm chứng (“đã sửa mọi vấn đề liên quan”).
- Để nguyên nội dung giữ chỗ trong template.

Nếu reviewer cần biết điều gì, hãy nói thẳng: “Tôi chưa chắc tên người dùng trống có được phép với registry tùy chỉnh hay không, nên tôi giữ nguyên hành vi hiện tại ở trường hợp đó.”

## Giọng điệu

- Lịch sự và mặc định rằng người khác có ý tốt, kể cả khi họ trả lời ngắn gọn.
- Chỉ cần cảm ơn reviewer đã dành thời gian một lần; không cần cảm ơn ở từng bình luận.
- Đừng @mention maintainer liên tục hoặc nhắc đến những người không tham gia.
- Trao đổi trên issue hoặc pull request, không nhắn riêng, trừ khi maintainer mời.
- Viết bằng lời của bạn. Maintainer muốn biết rằng bạn hiểu thay đổi mình gửi.

## Hỏi thăm tiến độ

Nếu khoảng một tuần không có hồi âm, bạn có thể hỏi thăm nhẹ nhàng một lần:

> Xin phép hỏi thăm: PR đã sẵn sàng để review khi mọi người có thời gian. Tôi sẵn lòng chỉnh sửa nếu cần.

Nếu dự án có kênh chat dành cho contributor, bạn cũng có thể hỏi ở đó một lần. Sau đó hãy chờ; một số dự án phản hồi chậm.

## Danh sách kiểm tra

- [ ] Bình luận nhận phụ trách issue (nếu cần) cho thấy tôi đã hiểu vấn đề.
- [ ] Mô tả PR nêu điều gì sai, tôi đã đổi gì, đã kiểm tra ra sao và liên kết đến issue.
- [ ] Tôi đã xóa nội dung giữ chỗ trong template.
- [ ] Các lần hỏi thăm của tôi cách nhau đủ lâu và giữ giọng lịch sự.

Tiếp theo: [Review, phản hồi và lời từ chối](../08-reviews.md) (English)
