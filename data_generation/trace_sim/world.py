import networkx as nx

def build_world(count):
    """Four nodes per AGV: 20 nodes with the default fleet of five."""
    g = nx.DiGraph()
    def edge(a,b):
        ax,ay=g.nodes[a]['pos']; bx,by=g.nodes[b]['pos']
        g.add_edge(a,b,segment_id=f'{a}--{b}',length=((ax-bx)**2+(ay-by)**2)**.5,speed_limit=1.2)
    for i in range(count):
        for name,x,y,kind in [('home',0,i*4,'station'),('junction',3,i*4,'junction'),
                               ('shelf',6,i*4,'shelf'),('buffer',3,i*4+1,'staging')]:
            g.add_node(f'{name}_{i}',pos=(x,y),kind=kind)
        route=[f'home_{i}',f'junction_{i}',f'shelf_{i}',f'buffer_{i}',f'home_{i}']
        for a,b in zip(route,route[1:]): edge(a,b)
    # Cross-lane routes permit an actual circular wait between occupied home nodes.
    for i in range(count):
        for j in range(count):
            if i != j: edge(f'home_{i}',f'home_{j}')
    return g
