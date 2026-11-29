def train_core(x, y):
    from sklearn.linear_model import HuberRegressor
    return HuberRegressor(epsilon=1.45, alpha=.08, max_iter=450).fit(x, y)

def model_value(model, x, ref):
    return model.predict(x)[0]
