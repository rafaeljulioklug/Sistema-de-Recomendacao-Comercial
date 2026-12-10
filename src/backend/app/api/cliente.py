from typing import Annotated, Any, Dict, List
from pydantic import BaseModel, Field, model_validator
from fastapi.responses import Response
from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from src.backend.app.api.deps import get_db, get_usuario_atual
from src.backend.app.models.usuario import Usuario
from src.backend.app.models.cliente import Cliente
from src.backend.app.schemas.cliente import ClienteOptionOut, ClienteDetalhesOut
from src.backend.app.services.associacao_service import (
    MAXIMO_PRODUTOS_SELECIONADOS,
    ServicoAssociacaoProdutos,
    SelecaoInvalida,
)
from src.backend.app.services.cliente_service import ClienteService
from src.backend.app.services.recompra_service import ServicoRecompra

router = APIRouter(prefix="/clientes", tags=["Clientes"])


class VisitaEntrada(BaseModel):
    agrupar_rede: bool = True
    fabrica_id: int | None = None
    abandono: bool = True
    recompra: bool = True
    mostrar_precos: bool = False
    produtos_ids: list[int] | None = Field(None, max_length=10000)

    @model_validator(mode="after")
    def validar(self):
        if not (self.abandono or self.recompra):
            raise ValueError("Selecione abandono ou recompra.")
        if self.produtos_ids == []:
            raise ValueError("Selecione pelo menos um produto.")
        return self


@router.post("/{cliente_id}/visita.pdf")
def exportar_visita(
    cliente_id: int,
    entrada: VisitaEntrada,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_usuario_atual),
):
    from src.backend.app.services.visita_service import preparar_visita
    from src.backend.app.services.pdf_service import pdf_visita

    dados = preparar_visita(db, cliente_id, entrada)
    if dados is None:
        raise HTTPException(404, "Cliente não encontrado.")
    return Response(
        pdf_visita(dados),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="preparacao-visita-{cliente_id}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/busca", response_model=List[ClienteOptionOut])
def buscar_clientes(
    termo: str = Query(
        ..., min_length=2, description="Razão Social, Nome Fantasia ou CNPJ/CPF"
    ),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_usuario_atual),
):
    servico = ClienteService(db_session=db)
    return servico.buscar_por_termo(termo)


@router.get(
    "/alertas/home",
    response_model=List[Dict[str, Any]],
    operation_id="obter_alertas_dashboard_api_v1_clientes_alertas_home_get",
)
def obter_alertas_inicio(
    limite: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_usuario_atual),
):
    servico = ServicoRecompra(db_session=db)
    return servico.obter_alertas_globais_alto_volume(limite_alertas=limite)


@router.post(
    "/cross-selling",
    response_model=List[Dict[str, Any]],
    operation_id="obter_cross_selling_api_v1_clientes_cross_selling_post",
)
def obter_compras_conjuntas(
    produtos_ids: Annotated[
        List[int], Body(min_length=1, max_length=MAXIMO_PRODUTOS_SELECIONADOS)
    ],
    top_n: int = Query(4, ge=1, le=10),
    cliente_id: int | None = None,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_usuario_atual),
):
    if cliente_id is not None and db.get(Cliente, cliente_id) is None:
        raise HTTPException(404, "Cliente não encontrado.")
    servico = ServicoAssociacaoProdutos(db_session=db)
    try:
        return servico.recomendar_compras_conjuntas(
            produto_ids=produtos_ids, limite_sugestoes=top_n, cliente_id=cliente_id
        )
    except SelecaoInvalida as erro:
        raise HTTPException(422, str(erro)) from erro


@router.get("/{cliente_id}", response_model=ClienteDetalhesOut)
def obter_ficha_cliente(
    cliente_id: int,
    agrupar_rede: bool = True,
    fabrica_id: int | None = None,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_usuario_atual),
):
    """Dossiê 360 do cliente: faturamento recente, ciclo por fábrica, reposições e abandono."""
    service = ClienteService(db_session=db)
    detalhes = service.obter_dossie_cliente(cliente_id, agrupar_rede=agrupar_rede, fabrica_id=fabrica_id)

    if not detalhes:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cliente não localizado na base.",
        )

    return detalhes
