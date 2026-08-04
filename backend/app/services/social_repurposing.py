"""Declinaison sociale de l'article (`04-declinaison-sociale.md`).

Genere a partir de l'article, jamais a partir de zero (#principes) : le
prompt recoit `body_markdown` complet en contexte, pas de re-sourcing
independant depuis `monitoring_signals`. Un seul prompt (`component =
social_repurposing`), invoque une fois par plateforme — deux appels minimum
par run (#contrat-de-sortie) — voir le changelog de
`prompts/social_repurposing/v1.md` pour l'arbitrage entre prompt unique et
prompts separes.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    TARGET_TYPE_SOCIAL_POST,
    Article,
    Component,
    Run,
    SocialPlatform,
    SocialPost,
    User,
)
from app.services import llm_calls, prompts
from app.services.llm import GenerationParams, LLMMessage, MessageRole
from app.services.llm_provider import ResolvedLLMProvider

_PLATFORM_LABELS = {
    SocialPlatform.LINKEDIN: "LinkedIn",
    SocialPlatform.TWITTER: "Twitter/X",
}


def _build_messages(
    prompt_content: str, article: Article, platform: SocialPlatform
) -> list[LLMMessage]:
    user_content = (
        f"Plateforme ciblee pour cet appel : {_PLATFORM_LABELS[platform]}\n\n"
        f"Article :\n{article.body_markdown}"
    )
    return [
        LLMMessage(role=MessageRole.SYSTEM, content=prompt_content),
        LLMMessage(role=MessageRole.USER, content=user_content),
    ]


def generate_social_post(
    session: Session,
    user: User,
    run: Run,
    article: Article,
    platform: SocialPlatform,
    *,
    provider: ResolvedLLMProvider,
) -> SocialPost:
    """Genere le post d'une plateforme — un appel LLM par plateforme.

    Isolation : `article` doit appartenir a `user.id`. `social_posts` ne
    porte pas de `user_id` propre — son isolation passe entierement par
    `article_id` -> `articles.user_id`
    (`app/models/generation.py`, docstring de module) ; cette verification
    est donc le seul point qui l'assure explicitement a l'ecriture.
    """
    if article.user_id != user.id:
        raise ValueError("Article d'un autre utilisateur.")

    settings = get_settings()
    prompt_version = prompts.get_active_prompt_version(
        session, Component.SOCIAL_REPURPOSING
    )

    post_id = uuid.uuid4()
    completion = llm_calls.call_llm(
        provider.client,
        component=Component.SOCIAL_REPURPOSING,
        messages=_build_messages(prompt_version.content, article, platform),
        model_name=provider.model_name,
        params=GenerationParams(max_tokens=settings.social_post_max_tokens),
        run_id=run.id,
        target_type=TARGET_TYPE_SOCIAL_POST,
        target_id=post_id,
        prompt_version_id=prompt_version.id,
    )

    post = SocialPost(
        id=post_id,
        article_id=article.id,
        platform=platform,
        prompt_version_id=prompt_version.id,
        content=completion.content.strip(),
    )
    session.add(post)
    session.flush()
    return post


def generate_social_posts(
    session: Session,
    user: User,
    run: Run,
    article: Article,
    *,
    provider: ResolvedLLMProvider,
) -> list[SocialPost]:
    """Genere les posts pour toutes les plateformes v1 (LinkedIn, Twitter/X).

    Tous via le meme `provider` que l'article — jamais de melange de
    fournisseur au sein d'un run (#interfaces-avec-les-autres-composants).
    """
    return [
        generate_social_post(session, user, run, article, platform, provider=provider)
        for platform in SocialPlatform
    ]
