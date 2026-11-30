import networkx as nx
import simpy

class Reservations:
    def __init__(self, sim):
        self.sim=sim
        keys=['workzone_permit']+[f'node:{n}' for n in sim.world]
        keys += [d['segment_id'] for _,_,d in sim.world.edges(data=True)]
        self.resources={key:simpy.Resource(sim.env,capacity=1) for key in keys}
        self.owner={key:None for key in keys}
        self.history=[]

    def log(self, robot, event, key, blocked=None):
        self.sim.emit('FleetRoutePlan',robot,event=event,route_id=self.sim.route_id(robot),
                      resource_id=key,blocked_by=blocked)

    def acquire(self, robot, key):
        if key in robot.held: return
        robot.status='WAITING'; robot.waiting_since=self.sim.env.now
        request=self.resources[key].request()
        robot.pending=(key,request)
        self.log(robot,'requested',key,self.owner[key])
        try:
            yield request
            assert self.owner[key] is None, 'Double ownership'
            self.owner[key]=robot.id; robot.held[key]=request
            robot.pending=None; robot.waiting_since=None
            self.history.append((self.sim.env.now,'grant',key,robot.id))
            self.log(robot,'granted',key)
        except simpy.Interrupt:
            # A grant can occur in this time slice before the process resumes.
            if request in self.resources[key].users:
                self.resources[key].release(request)
            else: request.cancel()
            robot.pending=None; robot.waiting_since=None
            raise

    def release(self, robot, key):
        if key in robot.held:
            assert self.owner[key]==robot.id
            request=robot.held.pop(key)
            self.owner[key]=None
            self.resources[key].release(request)
            self.history.append((self.sim.env.now,'release',key,robot.id))
            self.log(robot,'released',key)

    def release_except_node(self, robot):
        for key in list(robot.held):
            if key != f'node:{robot.node}': self.release(robot,key)

    def blocked_by(self, robot):
        return self.owner[robot.pending[0]] if robot.pending else None

    def cycles(self):
        graph=nx.DiGraph()
        for robot in self.sim.agvs:
            holder=self.blocked_by(robot)
            if holder and holder!=robot.id: graph.add_edge(robot.id,holder)
        return sorted([sorted(c) for c in nx.simple_cycles(graph)])
