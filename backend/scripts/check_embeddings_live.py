from app.modules.rag.embeddings import create_bailian_embeddings


def main() -> None:
    embeddings = create_bailian_embeddings()
    vectors = embeddings.embed_documents(["如何上传文档？"])
    print(f"生成 {len(vectors)} 条向量，每条 {len(vectors[0])} 维")


if __name__ == "__main__":
    main()
