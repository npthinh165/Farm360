from .permissions import can
from .presentation import with_return


def quick_actions(request,batch=None,area=None):
    member=request.membership
    if not can(member,'submit') or (batch and batch.closed): return []
    context=f'batch={batch.pk}' if batch else f'area={area.pk}'
    def link(path):
        return with_return(path+('' if path.endswith('?') else '&')+context+'&modal=1',request.get_full_path())
    actions=[]
    if can(member,'care'):
        actions.append({'label':'+ Cho ăn / Thuốc','url':link('/operations/new/stock_out/?care=1')})
    actions.append({'label':'+ Báo ốm / Hao hụt','url':link('/operations/new/loss/?'),
        'alternate':link('/incidents/new/?') if can(member,'incident') else '', 'alternate_label':'Báo ốm / sự cố','primary_label':'Ghi hao hụt'})
    actions.append({'label':'+ Chuyển chuồng','url':link('/operations/new/transfer/?')})
    actions.append({'label':'$ Xuất bán','url':link('/operations/new/animal_out/?')})
    return actions
