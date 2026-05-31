"""
Визуализация графа MAS-coding.
Запуск: python draw_graph.py
"""
from src.mas_coding.graph import build_graph

graph = build_graph()

# Mermaid — вставить на https://mermaid.live
mermaid = graph.get_graph().draw_mermaid()
with open("graph.mmd", "w", encoding="utf-8") as f:
    f.write(mermaid)

print("=" * 60)
print("Откройте https://mermaid.live и вставьте код ниже:")
print("=" * 60)
print(mermaid)
print("=" * 60)
print("Файл также сохранён в graph.mmd")
