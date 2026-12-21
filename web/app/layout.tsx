import "./style.css";
import "./reader.css";
export const metadata = {
  title: "ResearchBox · 论文研究工作台",
  description: "发现、阅读与整理学术论文",
};
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
