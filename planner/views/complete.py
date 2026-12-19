"""自作 LLM（planner/autocomplete）によるタスク名の入力補完の API。"""
from django.http import JsonResponse

from ..autocomplete import complete

# 補完を始める最小の文字数
MIN_COMPLETE_CHARS = 1


def complete_api(request):
    q = request.GET.get("q", "")
    if len(q) < MIN_COMPLETE_CHARS:
        return JsonResponse({"ready": True, "suggestions": []})
    try:
        return JsonResponse({"ready": True, "suggestions": complete.suggest(q)})
    except complete.NotReady as e:
        return JsonResponse({"ready": False, "message": str(e), "suggestions": []})
