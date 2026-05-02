from support_agent.rag import VectorStore

if __name__ == "__main__":
    count = VectorStore().build()
    print(f"Indexed {count} knowledge chunks.")
