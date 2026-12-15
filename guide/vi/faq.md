# Câu hỏi thường gặp dành cho người mới

Những câu trả lời ngắn gọn cho các câu hỏi thường gặp trước và sau pull request đầu tiên. Mỗi câu trả lời đều có liên kết đến chương giải thích chi tiết hơn.

## Trước khi bắt đầu

### Tôi có cần hỏi trước khi bắt đầu làm một issue không?

Điều này tùy thuộc vào từng dự án. Hãy xem `CONTRIBUTING.md`: một số dự án yêu cầu bạn bình luận trước, một số dùng lệnh `/claim` hoặc `/assign` để nhận issue, còn một số cho phép bạn mở PR ngay. Nếu hướng dẫn không đề cập gì và issue khá nhỏ, bạn thường có thể mở pull request trực tiếp. Với những công việc lớn hơn, hãy bình luận trước để tránh lãng phí thời gian của mọi người. Xem thêm [chương 7](07-communication.md#nhận-phụ-trách-issue).

### Làm thế nào để nhận một issue mà không nói những câu quá chung chung?

Đừng chỉ hỏi "Tôi có thể làm việc này không?". Hãy nói bạn đã tìm hiểu được gì và dự định thay đổi những gì trong hai hoặc ba câu. Maintainer có thể đồng ý hoặc đề xuất hướng làm tốt hơn trước khi bạn viết code. Bạn có thể xem ví dụ trong [chương 7](07-communication.md#nhận-phụ-trách-issue).

### Có người đã bình luận "Tôi sẽ làm issue này" từ vài tuần trước nhưng vẫn chưa mở PR. Tôi có thể nhận issue đó không?

Trước tiên, hãy hỏi ngay trên issue: "Bạn vẫn đang làm việc này chứ? Nếu không, tôi muốn tiếp tục thực hiện." Nếu sau vài ngày vẫn không có câu trả lời, hãy nhờ maintainer chuyển issue cho bạn. Đừng tự ý mở một pull request cạnh tranh khi chưa hỏi. Xem thêm [chương 4](04-find-an-issue.md#có-ai-đang-thực-hiện-issue-này-chưa).

### Tôi nên nhận bao nhiêu issue cùng một lúc?

Một issue. Chỉ nhận issue tiếp theo sau khi pull request đầu tiên của bạn đã được mở.

### Tôi không chắc mình có thể hoàn thành issue. Tôi có nên thử không?

Có, nhưng hãy chọn công việc mà bạn có thể ước lượng được. Nếu bạn có thể tái hiện vấn đề và tìm ra phần code liên quan trong vòng một giờ, đó có thể là một lựa chọn phù hợp. Nếu gặp khó khăn, bạn hoàn toàn có thể thông báo trên issue và tự bỏ nhận issue đó. Xem thêm [chương 4](04-find-an-issue.md#bạn-có-thể-hoàn-thành-issue-này-không).

## Quy định và thủ tục

### Bot yêu cầu tôi ký CLA. Điều đó có bình thường không?

Có. Contributor License Agreement (CLA) là thỏa thuận cấp cho dự án quyền sử dụng những thay đổi bạn đóng góp. Bạn chỉ cần ký trực tuyến một lần và thỏa thuận đó áp dụng cho các lần đóng góp sau. Hãy đọc kỹ nội dung. Nếu bạn đóng góp với tư cách nhân viên của một công ty, hãy kiểm tra xem công ty có cần ký hay không. Xem thêm [chương 6](06-rules-before-you-start.md#thỏa-thuận-cấp-phép-đóng-góp-cla).

### Kiểm tra DCO thất bại. Tôi phải sửa thế nào?

Mỗi commit cần có dòng `Signed-off-by:` khớp với tác giả của commit. Hãy thêm dòng này vào tất cả commit trên branch rồi push lại:

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

Từ những lần commit tiếp theo, hãy dùng `git commit -s`. Xem thêm [chương 6](06-rules-before-you-start.md#developer-certificate-of-origin-dco).

### Tôi có thể sử dụng công cụ AI không?

Hãy kiểm tra chính sách của dự án trước khi bắt đầu. Một số dự án cấm đóng góp được tạo bằng AI, một số yêu cầu bạn công khai việc sử dụng AI, còn nhiều dự án không đề cập đến vấn đề này. Dù quy định thế nào, bạn vẫn chịu trách nhiệm về từng dòng code: hãy hiểu, kiểm thử và có khả năng giải thích chúng khi review. Xem thêm [chương 6](06-rules-before-you-start.md#đóng-góp-có-ai-hỗ-trợ).

### Bot đã đóng PR hoặc gắn nhãn spam cho PR của tôi. Tôi nên làm gì?

Hãy đọc thông báo của bot. Nhiều dự án tự động đóng pull request của người đóng góp lần đầu nếu PR không liên kết với issue hoặc không sử dụng đúng template. Hãy sửa theo yêu cầu hoặc lịch sự trả lời và nhờ maintainer xem xét. Xem thêm [chương 6](06-rules-before-you-start.md#quy-định-chống-spam-và-tự-động-hóa-cho-contributor-mới).

## Sau khi mở pull request

### Không ai phản hồi. Tôi nên chờ bao lâu?

Chờ một hoặc hai tuần là bình thường. Sau đó, hãy để lại một bình luận ngắn gọn và lịch sự để hỏi xem bạn có cần bổ sung gì không. Trong thời gian chờ, hãy giữ branch không có conflict. Sau một tháng, bạn có thể hỏi xem dự án còn cần thay đổi này không. Xem thêm [chương 8](08-reviews.md#khi-chưa-có-phản-hồi).

### CI báo lỗi nhưng tôi không hiểu nguyên nhân.

Mở job thất bại và cuộn đến lỗi đầu tiên, không phải lỗi cuối cùng. Chạy cùng lệnh đó trên máy của bạn. Nếu lỗi nằm trong phần code bạn không chỉnh sửa, hãy nói rõ điều đó trong pull request; có thể đó là một flaky test hoặc vấn đề trên branch chính. Xem thêm [chương 8](08-reviews.md#khi-ci-thất-bại).

### Maintainer yêu cầu tôi thay đổi. Tôi có cần mở PR mới không?

Không. Hãy push thêm commit vào cùng branch và pull request sẽ tự động được cập nhật. Trả lời từng bình luận để reviewer biết bạn đã xử lý xong. Xem thêm [chương 8](08-reviews.md#khi-nhận-được-yêu-cầu-thay-đổi).

### PR của tôi bị merge conflict.

Cập nhật branch từ branch chính của dự án, giải quyết những dòng bị xung đột rồi push lại:

```bash
git fetch upstream
git rebase upstream/main
# fix the files, then: git add <file> && git rebase --continue
git push --force-with-lease
```

Xem thêm [chương 5](05-first-pull-request.md).

### PR của tôi bị đóng mà không được merge. Tôi đã làm sai điều gì sao?

Không nhất thiết. Có thể người khác đã sửa vấn đề trước bạn hoặc dự án muốn một hướng tiếp cận khác. Hãy đọc lý do, cảm ơn họ và hỏi xem một phiên bản đã chỉnh sửa có còn hữu ích không. Xem thêm [chương 8](08-reviews.md#khi-pull-request-bị-đóng).

## Sau khi được merge

### Một PR được merge trong dự án nhỏ có được tính là đóng góp không?

Có. Một pull request được merge là đóng góp thực tế và công khai, bất kể quy mô dự án. Một vài thay đổi được merge trong một dự án mà bạn quan tâm có giá trị hơn nhiều so với hàng loạt sửa đổi một dòng rải rác ở nhiều repository. Xem thêm [chương 9](09-keep-going.md).

### Tôi nên làm gì tiếp theo?

Hãy tiếp tục với cùng dự án. Bạn đã biết cách build dự án và cách maintainer review code. Hãy chọn một issue lớn hơn một chút, hỗ trợ phân loại các issue mới hoặc review pull request của người khác. Xem thêm [chương 9](09-keep-going.md).
