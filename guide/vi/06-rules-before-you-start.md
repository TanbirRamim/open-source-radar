# 6. Những quy định cần kiểm tra trước khi bắt đầu

Mỗi dự án có quy định riêng về việc đóng góp. Một số chỉ là quy ước; số khác quyết định liệu pull request của bạn có được merge hay bị tự động đóng. Hãy kiểm tra trước khi viết code, tốt nhất là ngay sau khi chọn issue ở [chương 4](04-find-an-issue.md).

[Danh sách issue](../../issues/README.md) hiển thị các dấu hiệu được hệ thống tự động phát hiện cho từng dự án. Đó chỉ là gợi ý, không phải bảo đảm: hãy luôn đọc các tệp của chính dự án.

| Ghi chú trong danh sách | Ý nghĩa |
| --- | --- |
| ⚠️ AI restricted | Các tệp hướng dẫn đóng góp của dự án có vẻ cấm hoặc hạn chế đáng kể việc sử dụng nội dung do AI tạo |
| 🤖 disclose AI use | Dự án yêu cầu bạn công khai việc AI hỗ trợ |
| 📄 AI policy | Dự án có chính sách AI; hãy đọc chính sách đó |
| ✍️ CLA | Có thể bạn phải ký Thỏa thuận Cấp phép Đóng góp (Contributor License Agreement) |
| 🔏 DCO | Commit có thể phải có dòng `Signed-off-by` |

## Quy định thường nằm ở đâu

Hãy kiểm tra tất cả những nơi này, không chỉ `README`:

- `CONTRIBUTING.md` (ở thư mục gốc, `.github/` hoặc `docs/`)
- `.github/PULL_REQUEST_TEMPLATE.md` và các mẫu issue
- `CODE_OF_CONDUCT.md`
- `AI_POLICY.md`, `AGENTS.md`, `.github/copilot-instructions.md`, `.github/instructions/`, `.claude/`, `.cursor/rules`
- `DEVELOPMENT.md`, `docs/development/` hoặc trang hướng dẫn đóng góp trên website của dự án
- `.github/workflows/` (các quy trình tự động gắn nhãn, kiểm tra hoặc đóng pull request)

## Thỏa thuận cấp phép đóng góp (CLA)

CLA là thỏa thuận pháp lý cho phép dự án sử dụng đóng góp của bạn. Nhiều dự án do công ty hỗ trợ yêu cầu ký CLA.

- Thường bot sẽ bình luận dưới pull request đầu tiên kèm liên kết. Bạn ký trực tuyến một lần và thỏa thuận đó áp dụng cho các đóng góp sau trong tổ chức hoặc dự án tương ứng.
- Một số CLA gắn với tài khoản ở cấp tổ chức, chẳng hạn EasyCLA của Linux Foundation (được một số dự án CNCF sử dụng) hoặc CLA của Google.
- **Hãy đọc kỹ nội dung trước khi ký.** Nếu bạn đóng góp thay mặt công ty, công ty của bạn có thể cần ký CLA dành cho tổ chức.

## Developer Certificate of Origin (DCO)

DCO là lựa chọn nhẹ hơn CLA. Bạn xác nhận mình có quyền gửi đóng góp bằng cách thêm dòng sign-off vào từng commit:

```bash
git commit -s -m "fix: handle empty username"
# thêm dòng: Signed-off-by: Your Name <you@example.com>
```

Bot DCO sẽ kiểm tra từng commit trong pull request. Nếu quên, bạn có thể sửa bằng lệnh sau (xem lại cách push ở [chương 5](05-first-pull-request.md)):

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

Tên và email trong dòng sign-off phải khớp với thông tin tác giả commit.

## Đóng góp có AI hỗ trợ

Maintainer đã chứng kiến làn sóng pull request chất lượng thấp do AI tạo ra, nên ngày càng nhiều dự án có quy định rõ ràng về AI. Mỗi nơi một khác:

- **Cho phép AI hỗ trợ theo các tiêu chuẩn thông thường.** Bạn chịu trách nhiệm về từng dòng thay đổi và phải giải thích được chúng.
- **Cho phép nhưng yêu cầu công khai.** Bạn phải ghi trong mô tả pull request đã dùng công cụ nào và dùng để làm gì, hoặc thêm trailer như `Assisted-by:` vào commit.
- **Chỉ cho phép trao đổi do con người viết.** AI có thể hỗ trợ code, nhưng bạn phải tự viết bình luận trên issue và mô tả pull request.
- **Hạn chế hoặc cấm.** Một số dự án không nhận code hay tài liệu do AI tạo, hoặc không cho phép agent AI mở pull request.

Dù chính sách của dự án ra sao, những điều sau luôn đúng:

- Bạn phải hiểu và có thể giải thích mọi thay đổi mình gửi.
- Đừng để công cụ mở pull request hoặc đăng bình luận thay bạn khi bạn chưa tự xem lại.
- Tuân thủ chính xác quy định công khai việc dùng AI. Che giấu việc AI hỗ trợ khi dự án yêu cầu công khai có thể khiến bạn bị cấm đóng góp.

## Quy định chống spam và tự động hóa cho contributor mới

Để hạn chế spam, một số dự án chạy workflow tự động gắn nhãn hoặc đóng pull request. Một số quy định từng được áp dụng ở các dự án gồm:

- đóng pull request từ tài khoản đã mở PR ở nhiều repository không liên quan trong thời gian ngắn
- đóng PR từ tác giả gần đây có PR bị từ chối ở dự án khác
- đóng PR có tên branch giống tên công cụ AI (ví dụ `claude/...` hoặc `codex/...`)
- yêu cầu liên kết issue hoặc một nhãn cụ thể như `help wanted` trước khi nhận PR
- yêu cầu điền đầy đủ mọi mục trong pull request template
- giữ CI ở trạng thái chờ cho đến khi maintainer cho phép chạy lần đầu (điều này bình thường và không có gì đáng lo)

Hãy kiểm tra `.github/workflows/` để tìm các tệp có tên như `close-spam`, `first-interaction` hoặc `pr-checks` và xem quy định nào áp dụng. Lời khuyên thực tế: đóng góp đều đặn cho một vài dự án sẽ tốt hơn mở pull request ở hàng chục repository trong một tuần.

## Tuyên bố pháp lý và giấy phép

Một số dự án yêu cầu bạn kèm theo tuyên bố, chẳng hạn xác nhận bạn viết phần đóng góp đó và cấp phép cho dự án theo điều khoản của họ. Chỉ đưa ra tuyên bố đúng sự thật. Khi gửi đóng góp, nhìn chung bạn cấp phép cho dự án sử dụng đóng góp theo giấy phép của dự án; vì vậy, hãy kiểm tra xem giấy phép đó có phù hợp với bạn (và với công ty nếu bạn đóng góp thay mặt công ty) hay không.

## Danh sách kiểm tra

- [ ] Tôi đã đọc hướng dẫn đóng góp, pull request template và mọi chỉ dẫn về chính sách AI hoặc agent.
- [ ] Tôi biết có cần ký CLA hoặc thêm DCO sign-off hay không.
- [ ] Tôi biết quy ước đặt tên commit và tiêu đề pull request.
- [ ] Tôi đã kiểm tra `.github/workflows/` để xem có automation nào tự đóng pull request không.
- [ ] Nếu có AI hỗ trợ, tôi biết dự án yêu cầu công khai việc đó như thế nào.

Tiếp theo: [Trao đổi với maintainer](../07-communication.md) (English)
