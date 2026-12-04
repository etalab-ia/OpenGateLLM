from api.infrastructure.http.adapters.chat import ChatCompletionsAdapter


class EdenaiChatCompletionsAdapter(ChatCompletionsAdapter):
    TARGET_ENDPOINT_ROUTE = "/v3/chat/completions"
